
from contextlib import asynccontextmanager
from datetime import date
from typing import Any, Awaitable, Callable, Literal

from fastapi import FastAPI, HTTPException, Query, Header, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.integrations.tms_client import TMSClient
from backend.app.database.session import get_db
from backend.app.models.shipment import Shipment
from backend.app.models.action import Action
from backend.app.services.action_service import ActionService


# ==================================================
# APPLICATION LIFECYCLE
# ==================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.tms = TMSClient()
    yield
    await app.state.tms.close()


app = FastAPI(
    title="RescueFlow AI",
    description="AI-powered delivery failure recovery platform",
    version="1.0.0",
    lifespan=lifespan,
)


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
            conversation_id=None,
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

    except Exception:
        try:
            ActionService.mark_failed(
                db,
                action,
                "TMS operation failed or returned an error.",
            )
        except Exception:
            db.rollback()

        raise HTTPException(
            status_code=502,
            detail="Unable to complete the requested TMS operation.",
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
):
    try:
        return await app.state.tms.list_ndrs(
            status=status,
            page=page,
            per_page=per_page,
        )

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Unable to retrieve NDR records from the TMS.",
        )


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

    if request.date < date.today():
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
