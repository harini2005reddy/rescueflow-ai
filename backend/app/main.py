import asyncio
import hashlib
import secrets

from contextlib import asynccontextmanager
from datetime import date, datetime
from zoneinfo import ZoneInfo
from typing import Any, Awaitable, Callable, Literal

from fastapi import FastAPI, HTTPException, Query, Header, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.integrations.tms_client import TMSClient
from backend.app.database.session import get_db, SessionLocal
from backend.app.models.shipment import Shipment
from backend.app.models.action import Action
from backend.app.services.action_service import ActionService
from backend.app.models.conversation import Conversation
from backend.app.models.message import Message
from backend.app.models.ndr_polling_state import NDRPollingState
from backend.app.ai.graph import process_message
from backend.app.ai.pii_masker import safe_error_message
from backend.app.ai.response_templates import format_response, normalize_language, format_transaction_message
from backend.app.services.reminder_service import (
    schedule_reminder,
    process_due_reminders,
)
from backend.app.core.config import settings
# ==================================================
# APPLICATION LIFECYCLE
# ==================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.tms = TMSClient()
    app.state.ndr_poll_lock = asyncio.Lock()
    app.state.eval_tms_clients = {}

    async def reminder_worker():
        while True:
            try:
                await asyncio.to_thread(process_due_reminders)
            except Exception:
                import logging
                logging.getLogger(__name__).exception(
                    "Reminder worker failed."
                )

            await asyncio.sleep(
                settings.REMINDER_POLL_INTERVAL_SECONDS
            )

    async def ndr_poll_worker():
        import logging

        logger = logging.getLogger(__name__)

        while True:
            try:
                await poll_open_ndrs(
                    x_ndr_admin_key=settings.NDR_POLL_ADMIN_KEY
                )
            except Exception:
                logger.exception("Automatic NDR polling cycle failed.")

            await asyncio.sleep(
                max(30, settings.NDR_POLL_INTERVAL_SECONDS)
            )

    reminder_task = None
    ndr_poll_task = None

    if settings.REMINDER_ENABLED:
        reminder_task = asyncio.create_task(reminder_worker())

    if settings.NDR_POLLING_ENABLED:
        if settings.NDR_POLL_ADMIN_KEY:
            ndr_poll_task = asyncio.create_task(ndr_poll_worker())
        else:
            import logging
            logging.getLogger(__name__).error(
                "Automatic NDR polling is enabled, but the admin key is missing."
            )

    try:
        yield
    finally:
        for task in (reminder_task, ndr_poll_task):
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass


        for client in app.state.eval_tms_clients.values():
            await client.close()

        app.state.eval_tms_clients.clear()
        await app.state.tms.close()

app = FastAPI(
    title="RescueFlow AI",
    description="AI-powered delivery failure recovery platform",
    version="1.0.0",
    lifespan=lifespan,
)
def get_conversation_tms_client(conversation_id: int) -> TMSClient:
    return app.state.eval_tms_clients.get(
        conversation_id,
        app.state.tms,
    )

INDIA_TZ = ZoneInfo("Asia/Kolkata")

def india_today() -> date:
    """Return the current calendar date in the TMS operating timezone."""
    return datetime.now(INDIA_TZ).date()


def is_uncertain_tms_outcome(exc: Exception) -> bool:
    """Return True when a TMS error does not prove the write was rejected.

    Gateway/server errors and transport failures can happen after the upstream
    service has received a write. Keep these actions locked for reconciliation.
    Definitive ordinary 4xx responses (except timeout/rate-limit cases) are
    treated as rejected requests.
    """
    response = getattr(exc, "response", None)
    status_code = getattr(response, "status_code", None)

    if status_code is not None:
        return status_code >= 500 or status_code in {408, 425, 429}

    uncertain_exception_names = {
        "TimeoutError",
        "ConnectError",
        "ReadError",
        "WriteError",
        "NetworkError",
        "RemoteProtocolError",
        "PoolTimeout",
        "ConnectTimeout",
        "ReadTimeout",
        "WriteTimeout",
    }

    return isinstance(exc, TimeoutError) or type(exc).__name__ in uncertain_exception_names


# ==================================================
# REQUEST MODELS
# ==================================================

class ReattemptRequest(BaseModel):
    date: date
    slot: Literal["morning", "afternoon", "evening"]
    note: str = Field(
        default="Customer requested delivery reattempt",
        max_length=250,
    )
    confirmed: bool


class AddressUpdateRequest(BaseModel):
    line1: str = Field(min_length=3, max_length=200)
    landmark: str = Field(min_length=2, max_length=150)
    city: str = Field(min_length=2, max_length=100)
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")
    confirmed: bool


class PrepaidRequest(BaseModel):
    confirmed: bool


class OptOutRequest(BaseModel):
    confirmed: bool


class RTORequest(BaseModel):
    reason: str = Field(min_length=3, max_length=250)
    confirmed: bool
class CreateConversationRequest(BaseModel):
    awb: str = Field(min_length=5, max_length=100)
    customer_name: str = Field(default="Customer", max_length=150)
    ndr_reason: str = Field(default="Delivery failed", max_length=250)
    language: Literal["english", "hindi", "hinglish", "tamil"] = "english"


class CustomerMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
class TakeoverRequest(BaseModel):
    agent_name: str = Field(default="Operations Team", min_length=1, max_length=100)


class AgentMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    agent_name: str = Field(default="Operations Team", min_length=1, max_length=100)


class EvalConversationRequest(BaseModel):
    awb: str = Field(min_length=5, max_length=100)
    tms_api_key: str = Field(min_length=1, max_length=500)
# ==================================================
# DATABASE HELPERS
# ==================================================

def get_or_create_shipment(
    db: Session,
    awb: str,
    tms_data: dict[str, Any],
) -> Shipment:

    statement = select(Shipment).where(Shipment.awb == awb)
    shipment = db.execute(statement).scalar_one_or_none()

    if shipment is not None:
        return shipment

    data = tms_data.get("data", tms_data)

    shipment = Shipment(
        awb=awb,
        brand=data.get("brand"),
        status=data.get("status", "NDR"),
        payment_mode=data.get("payment_mode"),
        cod_amount=data.get("cod_amount"),
    )

    db.add(shipment)
    db.commit()
    db.refresh(shipment)

    return shipment


# ==================================================
# SHARED TMS ACTION HANDLER
# ==================================================

async def execute_tracked_action(
    *,
    awb: str,
    action_type: str,
    idempotency_key: str,
    request_data: dict[str, Any],
    operation: Callable[[], Awaitable[dict[str, Any]]],
    db: Session,
    conversation_id: int | None = None,
) -> dict[str, Any]:

    existing = ActionService.get_by_idempotency_key(
        db,
        idempotency_key,
    )

    if existing is not None:

        if existing.status == "success":
            return {
                "success": True,
                "duplicate": True,
                "message": "Previously completed action returned.",
                "awb": awb,
                "action_id": existing.id,
                "tms_result": existing.response_data,
            }

        raise HTTPException(
            status_code=409,
            detail=(
                f"An action with this idempotency key already exists "
                f"with status '{existing.status}'. "
                "Check its status before attempting another operation."
            ),
        )

    # Verify shipment exists locally or retrieve it from TMS.
    shipment_statement = select(Shipment).where(
        Shipment.awb == awb
    )

    shipment = db.execute(
        shipment_statement
    ).scalar_one_or_none()

    if shipment is None:
        try:
            tms_shipment = await app.state.tms.get_shipment(awb)
        except Exception:
            raise HTTPException(
                status_code=502,
                detail="Unable to verify shipment with the TMS.",
            )

        try:
            shipment = get_or_create_shipment(
                db,
                awb,
                tms_shipment,
            )
        except Exception:
            db.rollback()
            raise HTTPException(
                status_code=500,
                detail="Unable to save shipment in the database.",
            )

    # Create pending action before external write.
    try:
        action, created = ActionService.create_or_get_action(
            db,
            shipment_id=shipment.id,
            conversation_id=conversation_id,
            action_type=action_type,
            idempotency_key=idempotency_key,
            request_data=request_data,
        )
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to record the requested action.",
        )

    if not created:
        if action.status == "success":
            return {
                "success": True,
                "duplicate": True,
                "message": "Previously completed action returned.",
                "awb": awb,
                "action_id": action.id,
                "tms_result": action.response_data,
            }

        raise HTTPException(
            status_code=409,
            detail="This action already exists and requires status verification.",
        )

    # Perform TMS write only for a newly created action.
    try:
        result = await operation()

        ActionService.mark_success(
            db,
            action,
            result,
        )

        return {
            "success": True,
            "duplicate": False,
            "message": "TMS action completed successfully.",
            "awb": awb,
            "action_id": action.id,
            "tms_result": result,
        }

    except Exception as exc:
        error_details = safe_error_message(
            f"{type(exc).__name__}: {str(exc)}"
        )
        uncertain = is_uncertain_tms_outcome(exc)

        print("\n========== TMS ACTION ERROR ==========")
        print("Action:", action_type)
        print("Error type:", type(exc).__name__)

        response = getattr(exc, "response", None)
        if response is not None:
            print("HTTP Status:", response.status_code)

        print(
            "Outcome classification:",
            "pending_verification" if uncertain else "failed",
        )
        print("======================================\n")

        try:
            if uncertain:
                ActionService.mark_pending_verification(
                    db,
                    action,
                    error_details,
                )
            else:
                ActionService.mark_failed(
                    db,
                    action,
                    error_details,
                )
        except Exception:
            db.rollback()

        raise HTTPException(
            status_code=502,
            detail=(
                "TMS outcome is unknown and requires verification."
                if uncertain
                else "TMS rejected the requested operation."
            ),
        )

# ==================================================
# HEALTH ENDPOINTS
# ==================================================

@app.get("/")
async def root():
    return {
        "message": "Welcome to RescueFlow AI",
        "status": "running",
    }


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "rescueflow-api",
    }


# ==================================================
# NDR ENDPOINTS
# ==================================================

@app.get("/api/ndr")
async def get_ndrs(
    status: str = Query(
        default="open",
        pattern="^(open|closed)$",
    ),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=50, ge=1, le=100),
    awb: str | None = Query(default=None, min_length=5, max_length=100),
):
    try:
        return await app.state.tms.list_ndrs(
            status=status,
            page=page,
            per_page=per_page,
            awb=awb,
        )

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Unable to retrieve NDR records from the TMS.",
        )




# ==================================================
# ANALYTICS
# ==================================================

@app.get("/api/analytics/overview")
async def analytics_overview(
    db: Session = Depends(get_db),
):
    """Combine live TMS NDR metrics with locally tracked operations."""

    # Local database metrics.
    shipments = db.execute(
        select(Shipment)
    ).scalars().all()

    conversations = db.execute(
        select(Conversation)
    ).scalars().all()

    actions = db.execute(
        select(Action)
    ).scalars().all()

    contacted_shipment_ids = {
        conversation.shipment_id
        for conversation in conversations
    }

    action_status_counts = {
        "success": 0,
        "failed": 0,
        "pending": 0,
        "pending_verification": 0,
    }

    action_type_counts = {}

    for action in actions:
        action_status_counts[action.status] = (
            action_status_counts.get(action.status, 0) + 1
        )

        action_type_counts[action.action_type] = (
            action_type_counts.get(action.action_type, 0) + 1
        )

    conversation_status_counts = {}

    for conversation in conversations:
        conversation_status_counts[conversation.status] = (
            conversation_status_counts.get(
                conversation.status, 0
            ) + 1
        )

    successful_interventions = sum(
        1
        for action in actions
        if action.status == "success"
        and action.action_type != "opt_out"
    )

    # Fetch live NDR aggregates without downloading every record.
    live_records = []
    tms_error = None
    live_open_total = None
    live_closed_total = None

    try:
        async def fetch_live_ndr_summaries():
            summaries = {}

            for ndr_status in ("open", "closed"):
                result = await app.state.tms.list_ndrs(
                    status=ndr_status,
                    page=1,
                    per_page=50,
                )

                if not isinstance(result.get("data", []), list):
                    raise ValueError("Unexpected TMS NDR response format.")

                summaries[ndr_status] = result

            return summaries

        summaries = await asyncio.wait_for(
            fetch_live_ndr_summaries(),
            timeout=10.0,
        )

        live_open_total = int(summaries["open"].get("total", 0))
        live_closed_total = int(summaries["closed"].get("total", 0))

        live_records = (
            summaries["open"].get("data", [])
            + summaries["closed"].get("data", [])
        )

    except Exception as exc:
        tms_error = type(exc).__name__
        live_records = []
        live_open_total = None
        live_closed_total = None

    live_awbs = {
        str(record["awb"])
        for record in live_records
        if record.get("awb")
    }

    open_ndrs = sum(
        1 for record in live_records
        if str(record.get("status", "")).lower() == "open"
    )

    closed_ndrs = sum(
        1 for record in live_records
        if str(record.get("status", "")).lower() == "closed"
    )

    return {
        "local": {
            "total_shipments": len(shipments),
            "customers_contacted": len(contacted_shipment_ids),
            "total_conversations": len(conversations),
            "conversation_statuses": conversation_status_counts,
            "total_actions": len(actions),
            "successful_interventions": successful_interventions,
            "action_statuses": action_status_counts,
            "action_types": action_type_counts,
            "human_handovers": conversation_status_counts.get(
                "human_handover", 0
            ),
            "confirmed_rescues": None,
            "average_resolution_time": None,
            "resolution_metrics_note": (
                "Not available: delivery confirmation and "
                "resolution timestamps are not tracked locally."
            ),
        },
        "live_tms": {
            "available": tms_error is None,
            "total_ndr_records": (
                live_open_total + live_closed_total
                if live_open_total is not None and live_closed_total is not None
                else None
            ),
            "sampled_records": len(live_records),
            "sampled_unique_awbs": len(live_awbs),
            "open_ndrs": live_open_total,
            "closed_ndrs": live_closed_total,
            "error_type": tms_error,
        },
    }

# ==================================================
# SHIPMENT LOOKUP
# ==================================================

@app.get("/api/shipments/{awb}")
async def get_shipment_details(
    awb: str,
    db: Session = Depends(get_db),
):
    try:
        tms_result = await app.state.tms.get_shipment(awb)

        get_or_create_shipment(
            db,
            awb,
            tms_result,
        )

        return tms_result

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=502,
            detail="Unable to retrieve shipment details from the TMS.",
        )


# ==================================================
# SHIPMENT-LEVEL TIMELINE
# ==================================================

@app.get("/api/shipments/{awb}/timeline")
async def get_shipment_timeline(
    awb: str,
    db: Session = Depends(get_db),
):
    """Return the complete local event history for one shipment."""

    shipment = db.execute(
        select(Shipment).where(Shipment.awb == awb)
    ).scalar_one_or_none()

    if shipment is None:
        raise HTTPException(
            status_code=404,
            detail="Shipment not found.",
        )

    events = []

    def add_event(event_id, event_type, title, description, status, created_at):
        events.append({
            "_sort_time": created_at,
            "id": event_id,
            "event_type": event_type,
            "title": title,
            "description": description,
            "status": status,
            "created_at": created_at.isoformat() if created_at else None,
        })

    add_event(
        f"shipment-{shipment.id}",
        "shipment",
        "Shipment registered",
        f"Shipment {shipment.awb} was added to RescueFlow.",
        shipment.status,
        shipment.created_at,
    )

    conversations = db.execute(
        select(Conversation).where(
            Conversation.shipment_id == shipment.id
        )
    ).scalars().all()

    conversation_ids = [item.id for item in conversations]

    for conversation in conversations:
        add_event(
            f"conversation-{conversation.id}",
            "conversation",
            "Conversation created",
            "Customer support conversation started.",
            conversation.status,
            conversation.created_at,
        )

    messages = []
    if conversation_ids:
        messages = db.execute(
            select(Message).where(
                Message.conversation_id.in_(conversation_ids)
            )
        ).scalars().all()

    for message in messages:
        role = (message.role or "").lower()

        if role == "customer":
            title = "Customer message"
            description = "A message was received from the customer."
        elif role == "agent":
            title = "Human agent reply"
            description = "Operations Team sent a reply."
        else:
            title = "AI response"
            description = "RescueFlow AI sent a response."

        add_event(
            f"message-{message.id}",
            "message",
            title,
            description,
            "completed",
            message.created_at,
        )

    actions = db.execute(
        select(Action).where(
            Action.shipment_id == shipment.id
        )
    ).scalars().all()

    action_titles = {
        "reattempt": "Delivery reattempt requested",
        "address_update": "Address update requested",
        "prepaid": "Payment mode changed",
        "opt_out": "Customer opted out",
        "rto": "Return to origin requested",
    }

    for action in actions:
        add_event(
            f"action-{action.id}",
            "action",
            action_titles.get(
                action.action_type,
                action.action_type.replace("_", " ").title(),
            ),
            f"TMS action: {action.action_type.replace('_', ' ')}.",
            action.status,
            action.created_at,
        )

    events.sort(
        key=lambda event: event["_sort_time"],
    )

    for event in events:
        event.pop("_sort_time", None)

    return {
        "awb": shipment.awb,
        "shipment_status": shipment.status,
        "total": len(events),
        "events": events,
    }


# ==================================================
# ACTION HISTORY
# ==================================================

@app.get("/api/shipments/{awb}/actions")
async def get_shipment_actions(
    awb: str,
    db: Session = Depends(get_db),
):
    shipment = (
        db.query(Shipment)
        .filter(Shipment.awb == awb)
        .first()
    )

    if shipment is None:
        raise HTTPException(
            status_code=404,
            detail="Shipment not found.",
        )

    actions = (
        db.query(Action)
        .filter(Action.shipment_id == shipment.id)
        .order_by(Action.created_at.desc())
        .all()
    )

    return {
        "awb": awb,
        "total_actions": len(actions),
        "actions": [
            {
                "id": action.id,
                "action_type": action.action_type,
                "status": action.status,
                "request_data": action.request_data,
                "response_data": action.response_data,
                "error_message": action.error_message,
                "created_at": action.created_at.isoformat(),
                "updated_at": action.updated_at.isoformat(),
            }
            for action in actions
        ],
    }


# ==================================================
# DELIVERY REATTEMPT
# ==================================================

@app.post("/api/shipments/{awb}/reattempt")
async def schedule_reattempt(
    awb: str,
    request: ReattemptRequest,
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=8,
    ),
    db: Session = Depends(get_db),
):
    if not request.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Customer confirmation is required before rescheduling.",
        )

    if request.date < india_today():
        raise HTTPException(
            status_code=400,
            detail="Reattempt date cannot be in the past.",
        )

    payload = {
        "date": request.date.isoformat(),
        "slot": request.slot,
        "note": request.note,
    }

    return await execute_tracked_action(
        awb=awb,
        action_type="reattempt",
        idempotency_key=idempotency_key,
        request_data=payload,
        operation=lambda: app.state.tms.schedule_reattempt(
            awb=awb,
            date=payload["date"],
            slot=payload["slot"],
            note=payload["note"],
            idempotency_key=idempotency_key,
        ),
        db=db,
    )


# ==================================================
# ADDRESS UPDATE
# ==================================================

@app.post("/api/shipments/{awb}/address")
async def update_shipment_address(
    awb: str,
    request: AddressUpdateRequest,
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=8,
    ),
    db: Session = Depends(get_db),
):
    if not request.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Customer confirmation is required before updating the address.",
        )

    payload = {
        "line1": request.line1,
        "landmark": request.landmark,
        "city": request.city,
        "pincode": request.pincode,
    }

    return await execute_tracked_action(
        awb=awb,
        action_type="address_update",
        idempotency_key=idempotency_key,
        request_data=payload,
        operation=lambda: app.state.tms.update_address(
            awb=awb,
            line1=payload["line1"],
            landmark=payload["landmark"],
            city=payload["city"],
            pincode=payload["pincode"],
            idempotency_key=idempotency_key,
        ),
        db=db,
    )


# ==================================================
# PREPAID CONVERSION
# ==================================================

@app.post("/api/shipments/{awb}/prepaid")
async def convert_to_prepaid(
    awb: str,
    request: PrepaidRequest,
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=8,
    ),
    db: Session = Depends(get_db),
):
    if not request.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Customer confirmation is required before prepaid conversion.",
        )

    return await execute_tracked_action(
        awb=awb,
        action_type="prepaid",
        idempotency_key=idempotency_key,
        request_data={"mode": "prepaid"},
        operation=lambda: app.state.tms.change_payment_mode(
            awb=awb,
            idempotency_key=idempotency_key,
        ),
        db=db,
    )


# ==================================================
# CUSTOMER OPT-OUT
# ==================================================

@app.post("/api/shipments/{awb}/opt-out")
async def opt_out_customer(
    awb: str,
    request: OptOutRequest,
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=8,
    ),
    db: Session = Depends(get_db),
):
    if not request.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Customer opt-out confirmation is required.",
        )

    return await execute_tracked_action(
        awb=awb,
        action_type="opt_out",
        idempotency_key=idempotency_key,
        request_data={},
        operation=lambda: app.state.tms.opt_out(
            awb=awb,
            idempotency_key=idempotency_key,
        ),
        db=db,
    )


# ==================================================
# RETURN TO ORIGIN
# ==================================================

@app.post("/api/shipments/{awb}/rto")
async def confirm_rto(
    awb: str,
    request: RTORequest,
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=8,
    ),
    db: Session = Depends(get_db),
):
    if not request.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Customer confirmation is required before initiating RTO.",
        )

    payload = {"reason": request.reason}

    return await execute_tracked_action(
        awb=awb,
        action_type="rto",
        idempotency_key=idempotency_key,
        request_data=payload,
        operation=lambda: app.state.tms.confirm_rto(
            awb=awb,
            reason=payload["reason"],
            idempotency_key=idempotency_key,
        ),
        db=db,
    )

# ==================================================
# CONVERSATION MANAGEMENT
# ==================================================

@app.post("/api/conversations")
async def create_conversation(
    request: CreateConversationRequest,
    db: Session = Depends(get_db),
):
    """
    Create a conversation for an AWB.

    Verify the shipment with the TMS before creating
    the local conversation.
    """

    try:
        tms_result = await app.state.tms.get_shipment(
            request.awb
        )
    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Unable to verify shipment with the TMS.",
        )

    try:
        shipment = get_or_create_shipment(
            db,
            request.awb,
            tms_result,
        )

        initial_state = {
            "conversation_id": "",
            "awb": request.awb,
            "customer_name": request.customer_name,
            "messages": [],
            "latest_message": "",
            "ndr_reason": request.ndr_reason,
            "language": request.language,
            "current_state": "new",
            "is_opted_out": False,
            "is_abusive": False,
            "requires_human": False,
            "action_confirmed": False,
            "missing_fields": [],
        }

        conversation = Conversation(
            shipment_id=shipment.id,
            language=request.language,
            status="active",
            current_state="new",
            state_data=initial_state,
        )

        db.add(conversation)
        db.commit()
        db.refresh(conversation)

        initial_state["conversation_id"] = str(
            conversation.id
        )

        conversation.state_data = initial_state
        db.commit()
        schedule_reminder(db, conversation.id)
        return {
            "conversation_id": conversation.id,
            "awb": request.awb,
            "customer_name": request.customer_name,
            "status": conversation.status,
            "current_state": conversation.current_state,
            "message": "Conversation created successfully.",
        }

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to create conversation.",
        )
@app.post("/api/eval/conversations")
async def create_eval_conversation(
    request: EvalConversationRequest,
    db: Session = Depends(get_db),
):
    """
    Start an evaluator conversation using the supplied TMS API key.
    """

    if not request.tms_api_key.strip():
        raise HTTPException(
            status_code=400,
            detail="A valid TMS API key is required.",
        )

    eval_tms = TMSClient(api_key=request.tms_api_key)

    try:
        # Find the requested open NDR.
        ndr_result = await eval_tms.list_ndrs(
            status="open",
            page=1,
            per_page=50,
            awb=request.awb,
        )

        ndr_records = ndr_result.get("data", [])

        ndr = next(
            (
                record
                for record in ndr_records
                if record.get("awb") == request.awb
            ),
            None,
        )

        if ndr is None:
            raise HTTPException(
                status_code=404,
                detail="No open NDR found for this AWB.",
            )

        # Fetch shipment information using the same credentials.
        tms_result = await eval_tms.get_shipment(request.awb)

        shipment = get_or_create_shipment(
            db,
            request.awb,
            tms_result,
        )

        customer = ndr.get("customer") or {}

        if isinstance(customer, dict):
            customer_name = (
                customer.get("name")
                or customer.get("customer_name")
                or "Customer"
            )
            preferred_language = normalize_language(
                customer.get("preferred_language")
                or customer.get("language")
            )
        else:
            customer_name = str(customer) if customer else "Customer"
            preferred_language = "english"

        reason = (
            ndr.get("courier_remark")
            or ndr.get("reason_code")
            or "Delivery attempt unsuccessful"
        )

        initial_state = {
            "conversation_id": "",
            "awb": request.awb,
            "customer_name": customer_name,
            "messages": [],
            "latest_message": "",
            "ndr_reason": reason,
            "language": preferred_language,
            "current_state": "new",
            "is_opted_out": False,
            "is_abusive": False,
            "requires_human": False,
            "action_confirmed": False,
            "missing_fields": [],
        }

        conversation = Conversation(
            shipment_id=shipment.id,
            language=preferred_language,
            status="active",
            current_state="new",
            state_data=initial_state,
        )

        db.add(conversation)
        db.commit()
        db.refresh(conversation)

        initial_state["conversation_id"] = str(conversation.id)

        # Create and persist the opening message.
        opening_message = format_response(
            "opening",
            preferred_language,
            customer_name=customer_name,
            reason=reason,
        )

        initial_state["messages"] = [
            {
                "role": "assistant",
                "content": opening_message,
            }
        ]

        conversation.state_data = initial_state

        db.add(
            Message(
                conversation_id=conversation.id,
                role="assistant",
                content=opening_message,
                language="english",
            )
        )

        db.commit()
        schedule_reminder(db, conversation.id)
        # Keep the client for subsequent evaluator messages.
        app.state.eval_tms_clients[conversation.id] = eval_tms

        return {
            "conversation_id": conversation.id,
            "messages": [
                {
                    "text": opening_message,
                }
            ],
        }

    except HTTPException:
        db.rollback()
        await eval_tms.close()
        raise

    except Exception:
        db.rollback()
        await eval_tms.close()

        raise HTTPException(
            status_code=502,
            detail="Unable to start evaluator conversation.",
        )


@app.post("/api/admin/ndr/poll")
async def poll_open_ndrs(
    x_ndr_admin_key: str = Header(default="", alias="X-NDR-Admin-Key"),
):
    """
    Discover open NDRs using a persistent pagination cursor.
    Creates local conversations and opening messages only.
    Does not send external customer messages.
    """

    configured_key = settings.NDR_POLL_ADMIN_KEY

    if not configured_key:
        raise HTTPException(
            status_code=503,
            detail="NDR polling admin key is not configured.",
        )

    if not secrets.compare_digest(x_ndr_admin_key, configured_key):
        raise HTTPException(
            status_code=401,
            detail="Invalid admin key.",
        )

    batch_size = max(1, settings.NDR_POLL_BATCH_SIZE)
    max_pages = max(1, settings.NDR_POLL_MAX_PAGES)

    stats = {
        "pages_scanned": 0,
        "records_examined": 0,
        "created": 0,
        "skipped": 0,
        "failed": 0,
    }

    async with app.state.ndr_poll_lock:
        with SessionLocal() as db:
            poll_state = db.get(NDRPollingState, 1)

            if poll_state is None:
                poll_state = NDRPollingState(
                    id=1,
                    next_page=1,
                    next_record_index=0,
                    last_status="not_started",
                )
                db.add(poll_state)
                db.commit()
                db.refresh(poll_state)

            page = max(1, poll_state.next_page)
            record_index = max(0, poll_state.next_record_index)

            try:
                while stats["pages_scanned"] < max_pages:
                    result = await app.state.tms.list_ndrs(
                        status="open",
                        page=page,
                        per_page=50,
                    )

                    records = result.get("data") or []
                    stats["pages_scanned"] += 1

                    if not records:
                        page = 1
                        record_index = 0
                        poll_state.next_page = page
                        poll_state.next_record_index = record_index
                        break

                    if record_index >= len(records):
                        next_page = result.get("next_page")

                        if next_page is None:
                            page = 1
                            record_index = 0
                            poll_state.next_page = page
                            poll_state.next_record_index = record_index
                            break

                        page = int(next_page)
                        record_index = 0
                        poll_state.next_page = page
                        poll_state.next_record_index = record_index
                        db.commit()
                        continue

                    while record_index < len(records):
                        if stats["created"] >= batch_size:
                            break

                        ndr = records[record_index]
                        awb = str(ndr.get("awb") or "").strip()
                        record_failed = False

                        stats["records_examined"] += 1

                        try:
                            if not awb:
                                stats["skipped"] += 1
                            else:
                                shipment = db.execute(
                                    select(Shipment).where(
                                        Shipment.awb == awb
                                    )
                                ).scalar_one_or_none()

                                existing = None

                                if shipment is not None:
                                    existing = db.execute(
                                        select(Conversation.id)
                                        .where(
                                            Conversation.shipment_id
                                            == shipment.id
                                        )
                                        .limit(1)
                                    ).first()

                                if existing is not None:
                                    stats["skipped"] += 1
                                else:
                                    tms_result = (
                                        await app.state.tms.get_shipment(awb)
                                    )

                                    shipment = get_or_create_shipment(
                                        db,
                                        awb,
                                        tms_result,
                                    )

                                    existing = db.execute(
                                        select(Conversation.id)
                                        .where(
                                            Conversation.shipment_id
                                            == shipment.id
                                        )
                                        .limit(1)
                                    ).first()

                                    if existing is not None:
                                        stats["skipped"] += 1
                                    else:
                                        customer = ndr.get("customer") or {}

                                        if isinstance(customer, dict):
                                            customer_name = (
                                                customer.get("name")
                                                or customer.get("customer_name")
                                                or "Customer"
                                            )
                                            language = normalize_language(
                                                customer.get("preferred_language")
                                                or customer.get("language")
                                            )
                                        else:
                                            customer_name = "Customer"
                                            language = "english"

                                        reason = (
                                            ndr.get("courier_remark")
                                            or ndr.get("reason_code")
                                            or "Delivery attempt unsuccessful"
                                        )

                                        initial_state = {
                                            "conversation_id": "",
                                            "awb": awb,
                                            "customer_name": customer_name,
                                            "messages": [],
                                            "latest_message": "",
                                            "ndr_reason": reason,
                                            "language": language,
                                            "current_state": "new",
                                            "is_opted_out": False,
                                            "is_abusive": False,
                                            "requires_human": False,
                                            "action_confirmed": False,
                                            "missing_fields": [],
                                            "source": "automatic_ndr_poll",
                                        }

                                        conversation = Conversation(
                                            shipment_id=shipment.id,
                                            language=language,
                                            status="active",
                                            current_state="new",
                                            state_data=initial_state,
                                        )

                                        db.add(conversation)
                                        db.flush()

                                        initial_state["conversation_id"] = str(
                                            conversation.id
                                        )

                                        opening_message = format_response(
                                            "opening",
                                            language,
                                            customer_name=customer_name,
                                            reason=reason,
                                        )

                                        initial_state["messages"] = [{
                                            "role": "assistant",
                                            "content": opening_message,
                                        }]

                                        conversation.state_data = initial_state

                                        db.add(
                                            Message(
                                                conversation_id=conversation.id,
                                                role="assistant",
                                                content=opening_message,
                                                language=language,
                                            )
                                        )

                                        db.commit()
                                        schedule_reminder(
                                            db,
                                            conversation.id,
                                        )
                                        stats["created"] += 1

                        except Exception:
                            db.rollback()
                            stats["failed"] += 1
                            record_failed = True
                            import logging
                            logging.getLogger(__name__).exception(
                                "Failed to process an NDR record."
                            )

                        # Keep the cursor on failed records for retry.
                        if record_failed:
                            break

                        # Advance only after success or an intentional skip.
                        record_index += 1
                        poll_state = db.get(NDRPollingState, 1)
                        poll_state.next_page = page
                        poll_state.next_record_index = record_index
                        db.commit()

                    if stats["failed"] > 0:
                        break

                    if stats["created"] >= batch_size:
                        break

                    if record_index >= len(records):
                        next_page = result.get("next_page")

                        if next_page is None:
                            page = 1
                            record_index = 0
                        else:
                            page = int(next_page)
                            record_index = 0

                        poll_state = db.get(NDRPollingState, 1)
                        poll_state.next_page = page
                        poll_state.next_record_index = record_index
                        db.commit()

                        if next_page is None:
                            break

                poll_state = db.get(NDRPollingState, 1)
                poll_state.last_polled_at = datetime.now(ZoneInfo("UTC"))
                poll_state.last_status = (
                    "partial_failure" if stats["failed"] else "completed"
                )
                poll_state.records_created += stats["created"]
                poll_state.records_skipped += stats["skipped"]
                db.commit()

            except Exception:
                db.rollback()
                import logging
                logging.getLogger(__name__).exception(
                    "Persistent NDR polling failed."
                )
                raise HTTPException(
                    status_code=502,
                    detail="Unable to retrieve open NDRs from TMS.",
                )

    return {
        "success": True,
        "message": "NDR polling completed. No external messages were sent.",
        **stats,
        "next_page": page,
        "next_record_index": record_index,
    }


# ==================================================
# CONVERSATION OPERATIONS
# ==================================================

@app.get("/api/conversations")
async def list_conversations(
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """List conversations for the operations console."""

    statement = (
        select(Conversation, Shipment)
        .join(Shipment, Conversation.shipment_id == Shipment.id)
    )

    if status:
        statement = statement.where(Conversation.status == status)

    total = db.execute(
        select(Conversation.id).where(
            Conversation.status == status
        ) if status else select(Conversation.id)
    ).scalars().all()

    rows = db.execute(
        statement
        .order_by(Conversation.updated_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).all()

    items = []
    for conversation, shipment in rows:
        state = conversation.state_data or {}
        latest = conversation.messages[-1] if conversation.messages else None

        items.append({
            "conversation_id": conversation.id,
            "shipment_id": shipment.id,
            "awb": shipment.awb,
            "customer_name": state.get("customer_name", "Customer"),
            "status": conversation.status,
            "current_state": conversation.current_state,
            "language": conversation.language,
            "handover_reason": conversation.handover_reason,
            "assigned_to": state.get("assigned_to"),
            "latest_message": (
                latest.content if latest else None
            ),
            "latest_message_at": (
                latest.created_at.isoformat() if latest else None
            ),
            "created_at": conversation.created_at.isoformat(),
            "updated_at": conversation.updated_at.isoformat(),
        })

    return {
        "items": items,
        "total": len(total),
        "page": page,
        "per_page": per_page,
    }


@app.post("/api/conversations/{conversation_id}/takeover")
async def takeover_conversation(
    conversation_id: int,
    request: TakeoverRequest,
    db: Session = Depends(get_db),
):
    """Assign a conversation to a human agent."""

    conversation = db.get(Conversation, conversation_id)

    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    if conversation.status not in ("active", "human_handover"):
        raise HTTPException(
            status_code=409,
            detail="This conversation cannot be taken over.",
        )

    state = dict(conversation.state_data or {})
    state["assigned_to"] = request.agent_name.strip()
    state["requires_human"] = True
    state["current_state"] = "human_handover"

    conversation.state_data = state
    conversation.status = "human_handover"
    conversation.current_state = "human_handover"

    if not conversation.handover_reason:
        conversation.handover_reason = "Assigned to human support."

    db.commit()

    return {
        "conversation_id": conversation.id,
        "status": conversation.status,
        "assigned_to": state["assigned_to"],
        "message": "Conversation assigned to human support.",
    }


@app.post("/api/conversations/{conversation_id}/human-messages")
async def send_human_message(
    conversation_id: int,
    request: AgentMessageRequest,
    db: Session = Depends(get_db),
):
    """Save a human agent reply without invoking the AI workflow."""

    conversation = db.get(Conversation, conversation_id)

    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    if conversation.status != "human_handover":
        raise HTTPException(
            status_code=409,
            detail="Conversation must be under human review.",
        )

    state = dict(conversation.state_data or {})
    assigned_to = state.get("assigned_to")

    if assigned_to and assigned_to != request.agent_name.strip():
        raise HTTPException(
            status_code=403,
            detail="This conversation is assigned to another agent.",
        )

    message = Message(
        conversation_id=conversation.id,
        role="agent",
        content=request.text.strip(),
        language=conversation.language,
    )

    db.add(message)
    db.flush()

    history = list(state.get("messages", []))
    history.append({
        "role": "agent",
        "content": request.text.strip(),
    })
    state["messages"] = history
    state["assigned_to"] = request.agent_name.strip()

    conversation.state_data = state
    conversation.updated_at = datetime.now(INDIA_TZ)

    db.commit()
    db.refresh(message)

    return {
        "conversation_id": conversation.id,
        "message": {
            "id": message.id,
            "role": message.role,
            "content": message.content,
            "created_at": message.created_at.isoformat(),
        },
    }


@app.post("/api/conversations/{conversation_id}/resume")
async def resume_ai_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
):
    """Return a human-reviewed conversation to AI handling."""

    conversation = db.get(Conversation, conversation_id)

    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    if conversation.status != "human_handover":
        raise HTTPException(
            status_code=409,
            detail="Only human-review conversations can be resumed.",
        )

    state = dict(conversation.state_data or {})
    state["requires_human"] = False
    state["current_state"] = "active"
    state.pop("assigned_to", None)

    conversation.state_data = state
    conversation.status = "active"
    conversation.current_state = "active"
    conversation.handover_reason = None
    conversation.updated_at = datetime.now(INDIA_TZ)

    db.commit()

    return {
        "conversation_id": conversation.id,
        "status": conversation.status,
        "message": "AI handling resumed.",
    }



# ==================================================
# CONVERSATION SHIPMENT TIMELINE
# ==================================================

@app.get("/api/conversations/{conversation_id}/timeline")
async def get_conversation_timeline(
    conversation_id: int,
    db: Session = Depends(get_db),
):
    """Return shipment, conversation, message and TMS action events."""

    conversation = db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id
        )
    ).scalar_one_or_none()

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    events = []

    def add_event(event_id, event_type, title, description, status, created_at):
        events.append({
            "_sort_time": created_at,
            "id": event_id,
            "event_type": event_type,
            "title": title,
            "description": description,
            "status": status,
            "created_at": created_at.isoformat() if created_at else None,
        })

    shipment = conversation.shipment

    if shipment is not None:
        add_event(
            f"shipment-{shipment.id}",
            "shipment",
            "Shipment registered",
            f"Shipment {shipment.awb} was added to RescueFlow.",
            shipment.status,
            shipment.created_at,
        )

    add_event(
        f"conversation-{conversation.id}",
        "conversation",
        "Conversation created",
        "Customer support conversation started.",
        conversation.status,
        conversation.created_at,
    )

    messages = db.execute(
        select(Message).where(
            Message.conversation_id == conversation_id
        )
    ).scalars().all()

    for message in messages:
        role = (message.role or "").lower()
        if role == "customer":
            title = "Customer message"
            description = "A message was received from the customer."
        elif role == "agent":
            title = "Human agent reply"
            description = "Operations Team sent a reply."
        else:
            title = "AI response"
            description = "RescueFlow AI sent a response."

        add_event(
            f"message-{message.id}",
            "message",
            title,
            description,
            "completed",
            message.created_at,
        )

    actions = db.execute(
        select(Action).where(
            Action.conversation_id == conversation_id
        )
    ).scalars().all()

    action_titles = {
        "reattempt": "Delivery reattempt requested",
        "address_update": "Address update requested",
        "prepaid": "Payment mode changed",
        "opt_out": "Customer opted out",
        "rto": "Return to origin requested",
    }

    for action in actions:
        add_event(
            f"action-{action.id}",
            "action",
            action_titles.get(
                action.action_type,
                action.action_type.replace("_", " ").title(),
            ),
            f"TMS action: {action.action_type.replace('_', ' ')}.",
            action.status,
            action.created_at,
        )

    events.sort(
        key=lambda event: event["_sort_time"],
        reverse=False,
    )

    for event in events:
        event.pop("_sort_time", None)

    return {
        "conversation_id": conversation.id,
        "awb": shipment.awb if shipment else None,
        "total": len(events),
        "events": events,
    }


# ==================================================
# GET CONVERSATION
# ==================================================

@app.get("/api/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
):
    """Retrieve conversation details and message history."""

    conversation = db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id
        )
    ).scalar_one_or_none()

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    return {
        "conversation_id": conversation.id,
        "shipment_id": conversation.shipment_id,
        "language": conversation.language,
        "status": conversation.status,
        "current_state": conversation.current_state,
        "handover_reason": conversation.handover_reason,
        "messages": [
            {
                "id": message.id,
                "role": message.role,
                "content": message.content,
                "language": message.language,
                "created_at": message.created_at.isoformat(),
            }
            for message in conversation.messages
        ],
    }


# ==================================================
# CUSTOMER MESSAGE PROCESSING
# ==================================================


@app.post("/api/conversations/{conversation_id}/messages")
async def send_conversation_message(
    conversation_id: int,
    request: CustomerMessageRequest,
    db: Session = Depends(get_db),
):
    """Process customer messages and execute confirmed reattempts."""

    conversation = db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id
        )
    ).scalar_one_or_none()

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )
    tms_client = get_conversation_tms_client(conversation.id)
    if conversation.status != "active":
        raise HTTPException(
            status_code=409,
            detail="This conversation is not active.",
        )

    shipment = db.execute(
        select(Shipment).where(
            Shipment.id == conversation.shipment_id
        )
    ).scalar_one_or_none()

    if shipment is None:
        raise HTTPException(
            status_code=404,
            detail="Associated shipment not found.",
        )

    state = dict(conversation.state_data or {})
    state["conversation_id"] = str(conversation.id)
    state["awb"] = shipment.awb

    history = list(state.get("messages", []))
    customer_message = request.text.strip()

    customer_record = Message(
        conversation_id=conversation.id,
        role="customer",
        content=customer_message,
        language=state.get("language", "english"),
    )

    db.add(customer_record)
    db.flush()

    history.append({
        "role": "customer",
        "content": customer_message,
    })

    state["messages"] = history
    state["latest_message"] = customer_message

    try:
        # 1. Process the customer message through LangGraph.
        result = process_message(state)

        response_text = result.get(
            "response",
            "Could you please provide more information?",
        )

        action_result = None
        action_status = None

        # 2. Process customer opt-out before any delivery action.
        if (
            result.get("is_opted_out") is True
            or result.get("current_state") == "opted_out"
        ):
            result["current_state"] = "opted_out"
            result["is_opted_out"] = True
            result["action_confirmed"] = False

            idempotency_key = (
                f"rf-conv-{conversation.id}-opt-out"
            )

            try:
                action_result = await execute_tracked_action(
                    awb=shipment.awb,
                    action_type="opt_out",
                    idempotency_key=idempotency_key,
                    request_data={},
                    operation=lambda: tms_client.opt_out(
                        awb=shipment.awb,
                        idempotency_key=idempotency_key,
                    ),
                    db=db,
                    conversation_id=conversation.id,
                )

                action_status = "success"

                response_text = format_transaction_message(
                    "opt_out_success",
                    result.get("language", conversation.language),
                )

            except Exception as exc:
                print(
                    "TMS OPT-OUT FAILURE:",
                    "Conversation ID:", conversation.id,
                    "Error type:", type(exc).__name__,
                )

                action_record = (
                    ActionService.get_by_idempotency_key(
                        db,
                        idempotency_key,
                    )
                )

                action_status = (
                    action_record.status
                    if action_record is not None
                    else "pending_verification"
                )

                # Keep local opt-out active even if TMS is unavailable.
                response_text = format_transaction_message(
                    "opt_out_pending",
                    result.get("language", conversation.language),
                )

            result["action_status"] = action_status
            result["action_result"] = action_result

        # 3. Execute only a customer-confirmed reattempt.
        elif (
            result.get("action_confirmed") is True
            and result.get("proposed_action") == "reattempt"
        ):
            date_value = result.get("reattempt_date")
            slot = result.get("reattempt_slot")

            if not date_value or not slot:
                response_text = format_transaction_message(
                    "reattempt_missing",
                    result.get("language", conversation.language),
                )

                result["current_state"] = "awaiting_details"
                result["action_confirmed"] = False
                result["missing_fields"] = [
                    field
                    for field, value in (
                        ("reattempt_date", date_value),
                        ("reattempt_slot", slot),
                    )
                    if not value
                ]

            else:
                try:
                    requested_date = date.fromisoformat(
                        str(date_value)
                    )

                    if requested_date < india_today():
                        raise ValueError(
                            "Requested delivery date is in the past."
                        )

                    if slot not in (
                        "morning",
                        "afternoon",
                        "evening",
                    ):
                        raise ValueError(
                            "Invalid delivery slot."
                        )

                    payload = {
                        "date": requested_date.isoformat(),
                        "slot": slot,
                        "note": (
                            "Customer confirmed delivery reattempt "
                            "through RescueFlow AI."
                        ),
                    }

                    # Same conversation + same request = same key.
                    idempotency_key = (
                        f"rf-conv-{conversation.id}-reattempt-"
                        f"{payload['date']}-{payload['slot']}"
                    )

                    action_result = await execute_tracked_action(
                        awb=shipment.awb,
                        action_type="reattempt",
                        idempotency_key=idempotency_key,
                        request_data=payload,
                        operation=lambda: (
                            tms_client.schedule_reattempt(
                                awb=shipment.awb,
                                date=payload["date"],
                                slot=payload["slot"],
                                note=payload["note"],
                                idempotency_key=idempotency_key,
                            )
                        ),
                        db=db,
                        conversation_id=conversation.id,
                    )

                    action_status = "success"

                    response_text = format_transaction_message(
                        "reattempt_success",
                        result.get("language", conversation.language),
                        date=payload["date"],
                        slot=slot,
                    )

                    result["current_state"] = "action_completed"
                    result["action_status"] = action_status
                    result["action_result"] = action_result

                except Exception as exc:
                    print(
                        "REATTEMPT FAILURE:",
                        "Conversation ID:", conversation.id,
                        "Error type:", type(exc).__name__,
                    )

                    # Never automatically retry an uncertain TMS write.
                    action_record = (
                        ActionService.get_by_idempotency_key(
                            db,
                            idempotency_key,
                        )
                    )

                    action_status = (
                        action_record.status
                        if action_record is not None
                        else "pending_verification"
                    )

                    response_text = format_transaction_message(
                        "action_verification_pending",
                        result.get("language", conversation.language),
                    )

                    result["current_state"] = "human_handover"
                    result["requires_human"] = True
                    result["handover_reason"] = (
                        "TMS reattempt action requires verification "
                        "by support."
                    )
                    result["action_status"] = action_status
                    result["action_error_type"] = type(exc).__name__
                    result["action_result"] = None

                    conversation.status = "human_handover"

        # Execute a customer-confirmed address update.
        elif (
            result.get("action_confirmed") is True
            and result.get("proposed_action") == "address_update"
        ):
            line1 = (result.get("address_line1") or "").strip()
            landmark = (result.get("landmark") or "").strip()
            city = (result.get("city") or "").strip()
            pincode = (result.get("pincode") or "").strip()

            required = {
                "address_line1": line1,
                "landmark": landmark,
                "city": city,
                "pincode": pincode,
            }

            missing = [name for name, value in required.items() if not value]

            if missing:
                response_text = format_transaction_message(
                    "address_missing",
                    result.get("language", conversation.language),
                )
                result["current_state"] = "awaiting_details"
                result["action_confirmed"] = False
                result["missing_fields"] = missing

            else:
                address_fingerprint = hashlib.sha256(
                    f"{line1}|{landmark}|{city}|{pincode}".encode()
                ).hexdigest()[:16]

                idempotency_key = (
                    f"rf-conv-{conversation.id}-address-"
                    f"{address_fingerprint}"
                )

                try:
                    serviceability = await tms_client.check_pincode(
                        pincode
                    )

                    if not (
                        serviceability.get("valid") is True
                        and serviceability.get("serviceable") is True
                    ):
                        response_text = format_transaction_message(
                            "pincode_unserviceable",
                            result.get("language", conversation.language),
                        )
                        result["current_state"] = "awaiting_details"
                        result["action_confirmed"] = False
                        result["action_status"] = "not_executed"

                    else:
                        payload = {
                            "line1": line1,
                            "landmark": landmark,
                            "city": city,
                            "pincode": pincode,
                        }

                        action_result = await execute_tracked_action(
                            awb=shipment.awb,
                            action_type="address_update",
                            idempotency_key=idempotency_key,
                            request_data=payload,
                            operation=lambda: tms_client.update_address(
                                awb=shipment.awb,
                                line1=line1,
                                landmark=landmark,
                                city=city,
                                pincode=pincode,
                                idempotency_key=idempotency_key,
                            ),
                            db=db,
                            conversation_id=conversation.id,
                        )

                        action_status = "success"
                        response_text = format_transaction_message(
                            "address_success",
                            result.get("language", conversation.language),
                        )
                        result["current_state"] = "action_completed"
                        result["action_status"] = action_status
                        result["action_result"] = action_result

                except Exception as exc:
                    print(
                        "ADDRESS UPDATE FAILURE:",
                        "Conversation ID:", conversation.id,
                        "Error type:", type(exc).__name__,
                    )

                    action_record = ActionService.get_by_idempotency_key(
                        db,
                        idempotency_key,
                    )
                    action_status = (
                        action_record.status
                        if action_record is not None
                        else "pending_verification"
                    )

                    response_text = format_transaction_message(
                        "action_verification_pending",
                        result.get("language", conversation.language),
                    )
                    result["current_state"] = "human_handover"
                    result["requires_human"] = True
                    result["handover_reason"] = (
                        "Address update requires TMS verification."
                    )
                    result["action_status"] = action_status
                    result["action_result"] = None
                    conversation.status = "human_handover"

        # Execute a customer-confirmed COD-to-prepaid conversion.
        elif (
            result.get("action_confirmed") is True
            and result.get("proposed_action") == "prepaid"
        ):
            idempotency_key = f"rf-conv-{conversation.id}-prepaid"

            try:
                action_result = await execute_tracked_action(
                    awb=shipment.awb,
                    action_type="prepaid",
                    idempotency_key=idempotency_key,
                    request_data={"mode": "prepaid"},
                    operation=lambda: tms_client.change_payment_mode(
                        awb=shipment.awb,
                        idempotency_key=idempotency_key,
                    ),
                    db=db,
                    conversation_id=conversation.id,
                )

                action_status = "success"
                response_text = format_transaction_message(
                    "prepaid_pending",
                    result.get("language", conversation.language),
                )

                result["current_state"] = "action_completed"
                result["action_status"] = action_status
                result["action_result"] = action_result

            except Exception as exc:
                print(
                    "PREPAID CONVERSION FAILURE:",
                    "Conversation ID:", conversation.id,
                    "Error type:", type(exc).__name__,
                )

                action_record = ActionService.get_by_idempotency_key(
                    db,
                    idempotency_key,
                )

                action_status = (
                    action_record.status
                    if action_record is not None
                    else "pending_verification"
                )

                response_text = format_transaction_message(
                    "action_verification_pending",
                    result.get("language", conversation.language),
                )

                result["current_state"] = "human_handover"
                result["requires_human"] = True
                result["handover_reason"] = (
                    "Prepaid conversion requires TMS verification."
                )
                result["action_status"] = action_status
                result["action_result"] = None
                conversation.status = "human_handover"

        # Execute a customer-confirmed Return to Origin request.
        elif (
            result.get("action_confirmed") is True
            and result.get("proposed_action") == "rto_request"
        ):
            reason = (
                result.get("rto_reason")
                or "Customer requested return to origin."
            )

            idempotency_key = f"rf-conv-{conversation.id}-rto"

            try:
                action_result = await execute_tracked_action(
                    awb=shipment.awb,
                    action_type="rto",
                    idempotency_key=idempotency_key,
                    request_data={"reason": reason},
                    operation=lambda: tms_client.confirm_rto(
                        awb=shipment.awb,
                        reason=reason,
                        idempotency_key=idempotency_key,
                    ),
                    db=db,
                    conversation_id=conversation.id,
                )

                action_status = "success"
                response_text = format_transaction_message(
                    "rto_success",
                    result.get("language", conversation.language),
                )

                result["current_state"] = "action_completed"
                result["action_status"] = action_status
                result["action_result"] = action_result

            except Exception as exc:
                print(
                    "RTO ACTION FAILURE:",
                    "Conversation ID:", conversation.id,
                    "Error type:", type(exc).__name__,
                )

                action_record = ActionService.get_by_idempotency_key(
                    db,
                    idempotency_key,
                )

                action_status = (
                    action_record.status
                    if action_record is not None
                    else "pending_verification"
                )

                response_text = format_transaction_message(
                    "action_verification_pending",
                    result.get("language", conversation.language),
                )

                result["current_state"] = "human_handover"
                result["requires_human"] = True
                result["handover_reason"] = (
                    "RTO request requires TMS verification."
                )
                result["action_status"] = action_status
                result["action_result"] = None
                conversation.status = "human_handover"

        # 3. Save the assistant response.
        assistant_record = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=response_text,
            language=result.get(
                "language",
                conversation.language,
            ),
        )

        db.add(assistant_record)

        history.append({
            "role": "assistant",
            "content": response_text,
        })

        # 4. Persist the updated AI workflow state.
        result["messages"] = history
        result["latest_message"] = customer_message

        conversation.state_data = dict(result)

        conversation.current_state = result.get(
            "current_state",
            "active",
        )

        conversation.language = result.get(
            "language",
            conversation.language,
        )

        conversation.handover_reason = result.get(
            "handover_reason"
        )

        if conversation.current_state == "human_handover":
            conversation.status = "human_handover"

        elif conversation.current_state == "opted_out":
            conversation.status = "opted_out"
        elif conversation.current_state == "abuse_closed":
            conversation.status = "abuse_closed"

        db.commit()
        db.refresh(assistant_record)

        return {
            "conversation_id": conversation.id,
            "awb": shipment.awb,
            "response": response_text,
            "language": conversation.language,
            "current_state": conversation.current_state,
            "requires_human": result.get(
                "requires_human",
                False,
            ),
            "action_confirmed": result.get(
                "action_confirmed",
                False,
            ),
            "proposed_action": result.get(
                "proposed_action"
            ),
            "action_status": action_status,
            "action_result": action_result,
            "missing_fields": result.get(
                "missing_fields",
                [],
            ),
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Unable to process the customer message.",
        )
@app.post("/api/eval/conversations/{conversation_id}/messages")
async def send_eval_message(
    conversation_id: int,
    request: CustomerMessageRequest,
    db: Session = Depends(get_db),
):
    """Evaluator-compatible customer message endpoint."""

    if conversation_id not in app.state.eval_tms_clients:
        raise HTTPException(
            status_code=404,
            detail="Evaluator conversation not found.",
        )

    result = await send_conversation_message(
        conversation_id=conversation_id,
        request=request,
        db=db,
    )

    return {
        "messages": [
            {
                "text": result["response"],
            }
        ]
    }