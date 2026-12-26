from uuid import uuid4
from unittest.mock import AsyncMock
import httpx
import pytest
from fastapi.testclient import TestClient
from datetime import timedelta
from backend.app.main import app
from backend.app.database.session import get_db
from backend.app.models.action import Action
from backend.app.models.shipment import Shipment
from backend.app.models.conversation import Conversation
from backend.app.models.message import Message
from backend.app import main as main_module
# ==================================================
# FIXTURES
# ==================================================

@pytest.fixture
def db_session():
    db = next(get_db())

    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


# ==================================================
# CUSTOMER CONFIRMATION TESTS
# ==================================================

def test_reattempt_requires_confirmation(client):
    response = client.post(
        "/api/shipments/TEST-AWB-001/reattempt",
        json={
            "date": "2026-12-26",
            "slot": "morning",
            "confirmed": False,
        },
        headers={"Idempotency-Key": "test-confirm-001"},
    )

    assert response.status_code == 400


def test_address_requires_confirmation(client):
    response = client.post(
        "/api/shipments/TEST-AWB-002/address",
        json={
            "line1": "Test Street",
            "landmark": "Near Test Park",
            "city": "Warangal",
            "pincode": "506001",
            "confirmed": False,
        },
        headers={"Idempotency-Key": "test-confirm-002"},
    )

    assert response.status_code == 400


def test_prepaid_requires_confirmation(client):
    response = client.post(
        "/api/shipments/TEST-AWB-003/prepaid",
        json={"confirmed": False},
        headers={"Idempotency-Key": "test-confirm-003"},
    )

    assert response.status_code == 400


def test_opt_out_requires_confirmation(client):
    response = client.post(
        "/api/shipments/TEST-AWB-004/opt-out",
        json={"confirmed": False},
        headers={"Idempotency-Key": "test-confirm-004"},
    )

    assert response.status_code == 400


def test_rto_requires_confirmation(client):
    response = client.post(
        "/api/shipments/TEST-AWB-005/rto",
        json={
            "reason": "Customer requested return",
            "confirmed": False,
        },
        headers={"Idempotency-Key": "test-confirm-005"},
    )

    assert response.status_code == 400


# ==================================================
# ACTION HISTORY TEST
# ==================================================

def test_action_history_for_unknown_shipment(client):
    response = client.get(
        "/api/shipments/UNKNOWN-AWB-999/actions"
    )

    assert response.status_code == 404


# ==================================================
# ACTION PERSISTENCE AND IDEMPOTENCY TEST
# ==================================================

def test_reattempt_success_and_action_persistence(
    client,
    db_session,
    monkeypatch,
):
    awb = "RF-PYTEST-REATTEMPT-001"
    key = "rf-pytest-reattempt-001"

    # Create a local test shipment.
    shipment = Shipment(
        awb=awb,
        brand="RescueFlow Test",
        status="NDR",
        payment_mode="COD",
        cod_amount=500,
    )

    db_session.add(shipment)
    db_session.commit()
    db_session.refresh(shipment)

    # Mock only the TMS write method.
    # Keep the original TMS client's close() method intact.
    mock_tms_write = AsyncMock(
        return_value={
            "success": True,
            "status": "reattempt_scheduled",
        }
    )

    monkeypatch.setattr(
        app.state.tms,
        "schedule_reattempt",
        mock_tms_write,
    )

    payload = {
        "date": (main_module.india_today() + timedelta(days=1)).isoformat(),
        "slot": "morning",
        "note": "Pytest customer confirmation",
        "confirmed": True,
    }

    # First request.
    response = client.post(
        f"/api/shipments/{awb}/reattempt",
        json=payload,
        headers={"Idempotency-Key": key},
    )

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["duplicate"] is False

    # Verify TMS was called once.
    mock_tms_write.assert_awaited_once()

    # Verify database persistence.
    action = (
        db_session.query(Action)
        .filter(Action.idempotency_key == key)
        .first()
    )

    assert action is not None
    assert action.status == "success"
    assert action.response_data["status"] == "reattempt_scheduled"

    # Verify action history.
    history = client.get(
        f"/api/shipments/{awb}/actions"
    )

    assert history.status_code == 200

    history_data = history.json()

    assert history_data["total_actions"] == 1
    assert history_data["actions"][0]["action_type"] == "reattempt"
    assert history_data["actions"][0]["status"] == "success"

    # Repeat using the same idempotency key.
    duplicate = client.post(
        f"/api/shipments/{awb}/reattempt",
        json=payload,
        headers={"Idempotency-Key": key},
    )

    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True

    # Ensure no second TMS write occurred.
    mock_tms_write.assert_awaited_once()

    # Ensure only one action exists.
    action_count = (
        db_session.query(Action)
        .filter(Action.idempotency_key == key)
        .count()
    )

    assert action_count == 1

    print("Action persistence: PASS")
    print("Action history: PASS")
    print("Duplicate protection: PASS")

    # Clean up database test records.
    db_session.delete(action)
    db_session.delete(shipment)
    db_session.commit()
def test_reattempt_504_sets_pending_verification(
    client,
    db_session,
    monkeypatch,
):
    awb = "RF-PYTEST-504-001"
    key = "rf-pytest-504-001"

    # Create a local test shipment.
    shipment = Shipment(
        awb=awb,
        brand="RescueFlow Test",
        status="NDR",
        payment_mode="COD",
        cod_amount=500,
    )

    db_session.add(shipment)
    db_session.commit()

    # Simulate a TMS HTTP 504 without making a real API request.
    request = httpx.Request(
        "POST",
        "https://example.com/reattempt",
    )
    response = httpx.Response(
        504,
        request=request,
        text="Simulated CloudFront Gateway Timeout",
    )

    mock_tms_write = AsyncMock(
        side_effect=httpx.HTTPStatusError(
            "Simulated TMS 504",
            request=request,
            response=response,
        )
    )

    monkeypatch.setattr(
        app.state.tms,
        "schedule_reattempt",
        mock_tms_write,
    )

    result = client.post(
        f"/api/shipments/{awb}/reattempt",
        json={
            "date": "2026-12-28",
            "slot": "afternoon",
            "note": "Simulated timeout test",
            "confirmed": True,
        },
        headers={"Idempotency-Key": key},
    )

    # API should report that the TMS outcome is unknown.
    assert result.status_code == 502
    assert "unknown" in result.json()["detail"].lower()

    # Verify the action is saved for reconciliation.
    action = (
        db_session.query(Action)
        .filter(Action.idempotency_key == key)
        .first()
    )

    assert action is not None
    assert action.status == "pending_verification"
    assert "504" in action.error_message

    # TMS should have been called exactly once.
    mock_tms_write.assert_awaited_once()

    # A repeat with the same key must not call TMS again.
    duplicate = client.post(
        f"/api/shipments/{awb}/reattempt",
        json={
            "date": "2026-12-28",
            "slot": "afternoon",
            "note": "Simulated timeout test",
            "confirmed": True,
        },
        headers={"Idempotency-Key": key},
    )

    assert duplicate.status_code == 409
    mock_tms_write.assert_awaited_once()

    print("TMS 504 classification: PASS")
    print("Pending verification persistence: PASS")
    print("Duplicate write prevention: PASS")

    # Clean up.
    db_session.delete(action)
    db_session.delete(shipment)
    db_session.commit()
def test_conversation_creation_with_mocked_tms(
    client,
    db_session,
    monkeypatch,
):
    awb = "RF-PYTEST-CONV-001"

    mock_get_shipment = AsyncMock(
        return_value={
            "data": {
                "brand": "RescueFlow Test",
                "status": "NDR",
                "payment_mode": "COD",
                "cod_amount": 500,
            }
        }
    )

    monkeypatch.setattr(
        app.state.tms,
        "get_shipment",
        mock_get_shipment,
    )

    response = client.post(
        "/api/conversations",
        json={
            "awb": awb,
            "customer_name": "Test Customer",
            "ndr_reason": "Customer not reachable",
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["awb"] == awb
    assert result["customer_name"] == "Test Customer"
    assert result["status"] == "active"
    assert result["current_state"] == "new"

    mock_get_shipment.assert_awaited_once_with(awb)

    conversation = (
        db_session.query(Conversation)
        .filter(
            Conversation.id == result["conversation_id"]
        )
        .first()
    )

    assert conversation is not None
    assert conversation.state_data["awb"] == awb
    assert conversation.state_data["customer_name"] == "Test Customer"

    print("Conversation creation: PASS")
    print("Initial workflow state: PASS")
    print("TMS verification mock: PASS")

    # Clean up test records.
    shipment = (
        db_session.query(Shipment)
        .filter(Shipment.awb == awb)
        .first()
    )

    db_session.delete(conversation)
    db_session.delete(shipment)
    db_session.commit()
def test_customer_message_processing_and_persistence(
    client,
    db_session,
    monkeypatch,
):
    awb = "RF-PYTEST-MESSAGE-001"

    # Create test shipment.
    shipment = Shipment(
        awb=awb,
        brand="RescueFlow Test",
        status="NDR",
        payment_mode="COD",
        cod_amount=500,
    )
    db_session.add(shipment)
    db_session.commit()
    db_session.refresh(shipment)

    # Create conversation.
    conversation = Conversation(
        shipment_id=shipment.id,
        language="english",
        status="active",
        current_state="new",
        state_data={
            "awb": awb,
            "messages": [],
            "language": "english",
            "current_state": "new",
            "is_opted_out": False,
        },
    )
    db_session.add(conversation)
    db_session.commit()
    db_session.refresh(conversation)

    # Mock LangGraph; no real LLM call.
    def mock_process_message(state):
        return {
            **state,
            "response": "Your delivery is currently being reviewed.",
            "language": "english",
            "current_state": "intent_detected",
            "requires_human": False,
            "action_confirmed": False,
            "proposed_action": None,
            "missing_fields": [],
        }

    monkeypatch.setattr(
        main_module,
        "process_message",
        mock_process_message,
    )

    response = client.post(
        f"/api/conversations/{conversation.id}/messages",
        json={"text": "Where is my delivery?"},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["conversation_id"] == conversation.id
    assert result["awb"] == awb
    assert result["response"] == (
        "Your delivery is currently being reviewed."
    )
    assert result["current_state"] == "intent_detected"
    assert result["action_confirmed"] is False

    # Verify both messages were saved.
    messages = (
        db_session.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .order_by(Message.id)
        .all()
    )

    assert len(messages) == 2
    assert messages[0].role == "customer"
    assert messages[0].content == "Where is my delivery?"
    assert messages[1].role == "assistant"
    assert messages[1].content == (
        "Your delivery is currently being reviewed."
    )

    # Verify workflow state was persisted.
    db_session.refresh(conversation)

    assert conversation.current_state == "intent_detected"
    assert len(conversation.state_data["messages"]) == 2

    print("Customer message processing: PASS")
    print("Assistant response persistence: PASS")
    print("Conversation state persistence: PASS")

    # Clean up.
    for message in messages:
        db_session.delete(message)

    db_session.delete(conversation)
    db_session.delete(shipment)
    db_session.commit()
def test_confirmed_reattempt_executes_tms_once(
    client,
    db_session,
    monkeypatch,
):
    from datetime import timedelta

    awb = "RF-PYTEST-CONFIRM-001"

    # Create test shipment.
    shipment = Shipment(
        awb=awb,
        brand="RescueFlow Test",
        status="NDR",
        payment_mode="COD",
        cod_amount=500,
    )
    db_session.add(shipment)
    db_session.commit()
    db_session.refresh(shipment)

    # Create conversation awaiting customer confirmation.
    conversation = Conversation(
        shipment_id=shipment.id,
        language="english",
        status="active",
        current_state="awaiting_confirmation",
        state_data={
            "awb": awb,
            "messages": [],
            "language": "english",
            "current_state": "awaiting_confirmation",
        },
    )
    db_session.add(conversation)
    db_session.commit()
    db_session.refresh(conversation)

    delivery_date = (
        main_module.india_today() + timedelta(days=2)
    ).isoformat()

    # Mock LangGraph confirmation.
    def mock_process_message(state):
        return {
            **state,
            "response": "Your delivery is being scheduled.",
            "language": "english",
            "current_state": "action_confirmed",
            "action_confirmed": True,
            "proposed_action": "reattempt",
            "reattempt_date": delivery_date,
            "reattempt_slot": "afternoon",
            "requires_human": False,
            "missing_fields": [],
        }

    monkeypatch.setattr(
        main_module,
        "process_message",
        mock_process_message,
    )

    # Mock TMS write.
    mock_tms_write = AsyncMock(
        return_value={
            "success": True,
            "status": "reattempt_scheduled",
        }
    )

    monkeypatch.setattr(
        app.state.tms,
        "schedule_reattempt",
        mock_tms_write,
    )

    response = client.post(
        f"/api/conversations/{conversation.id}/messages",
        json={"text": "Yes, please confirm."},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["action_confirmed"] is True
    assert result["action_status"] == "success"
    assert result["current_state"] == "action_completed"

    # Verify exactly one TMS call.
    mock_tms_write.assert_awaited_once()

    # Verify action persistence.
    action = (
        db_session.query(Action)
        .filter(
            Action.conversation_id == conversation.id
        )
        .first()
    )

    assert action is not None
    assert action.status == "success"
    assert action.action_type == "reattempt"

    # Verify conversation state.
    db_session.refresh(conversation)

    assert conversation.current_state == "action_completed"

    print("Customer confirmation: PASS")
    print("TMS writeback: PASS")
    print("Action persistence: PASS")
    print("Single TMS execution: PASS")

    # Clean up.
    db_session.delete(action)

    messages = (
        db_session.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .all()
    )

    for message in messages:
        db_session.delete(message)

    db_session.delete(conversation)
    db_session.delete(shipment)
    db_session.commit()
def test_conversation_504_triggers_human_handover(
    client,
    db_session,
    monkeypatch,
):
    awb = f"RF-PYTEST-CONV-504-{uuid4().hex[:8]}"

    shipment = Shipment(
        awb=awb,
        brand="RescueFlow Test",
        status="NDR",
        payment_mode="COD",
        cod_amount=500,
    )
    db_session.add(shipment)
    db_session.commit()
    db_session.refresh(shipment)

    conversation = Conversation(
        shipment_id=shipment.id,
        language="english",
        status="active",
        current_state="awaiting_confirmation",
        state_data={
            "awb": awb,
            "messages": [],
            "language": "english",
            "current_state": "awaiting_confirmation",
        },
    )
    db_session.add(conversation)
    db_session.commit()
    db_session.refresh(conversation)

    delivery_date = (
        main_module.india_today() + timedelta(days=2)
    ).isoformat()

    # Simulate a customer confirming the reattempt.
    def mock_process_message(state):
        return {
            **state,
            "response": "Processing your confirmation.",
            "language": "english",
            "current_state": "action_confirmed",
            "action_confirmed": True,
            "proposed_action": "reattempt",
            "reattempt_date": delivery_date,
            "reattempt_slot": "afternoon",
            "requires_human": False,
            "missing_fields": [],
        }

    monkeypatch.setattr(
        main_module,
        "process_message",
        mock_process_message,
    )

    # Simulate upstream CloudFront 504.
    request = httpx.Request(
        "POST",
        "https://example.com/reattempt",
    )
    upstream_response = httpx.Response(
        504,
        request=request,
        text="Simulated CloudFront Gateway Timeout",
    )

    mock_tms_write = AsyncMock(
        side_effect=httpx.HTTPStatusError(
            "Simulated TMS 504",
            request=request,
            response=upstream_response,
        )
    )

    monkeypatch.setattr(
        app.state.tms,
        "schedule_reattempt",
        mock_tms_write,
    )

    response = client.post(
        f"/api/conversations/{conversation.id}/messages",
        json={"text": "Yes, please confirm."},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["current_state"] == "human_handover"
    assert result["requires_human"] is True
    assert result["action_status"] == "pending_verification"
    assert "couldn't verify" in result["response"].lower()
    assert "successfully scheduled" not in result["response"].lower()

    mock_tms_write.assert_awaited_once()

    db_session.refresh(conversation)

    assert conversation.status == "human_handover"
    assert conversation.current_state == "human_handover"

    action = (
        db_session.query(Action)
        .filter(Action.conversation_id == conversation.id)
        .first()
    )

    assert action is not None
    assert action.status == "pending_verification"

    print("Conversation 504 handling: PASS")
    print("Human handover: PASS")
    print("No false success message: PASS")

    # Clean up.
    messages = (
        db_session.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .all()
    )

    for message in messages:
        db_session.delete(message)

    db_session.delete(action)
    db_session.delete(conversation)
    db_session.delete(shipment)
    db_session.commit()


def test_customer_opt_out_blocks_future_messages(
    client,
    db_session,
    monkeypatch,
):
    awb = f"RF-PYTEST-OPTOUT-{uuid4().hex[:8]}"

    # Create test shipment.
    shipment = Shipment(
        awb=awb,
        brand="RescueFlow Test",
        status="NDR",
        payment_mode="COD",
        cod_amount=500,
    )
    db_session.add(shipment)
    db_session.commit()
    db_session.refresh(shipment)

    # Create active conversation.
    conversation = Conversation(
        shipment_id=shipment.id,
        language="english",
        status="active",
        current_state="new",
        state_data={
            "awb": awb,
            "messages": [],
            "language": "english",
            "current_state": "new",
            "is_opted_out": False,
        },
    )
    db_session.add(conversation)
    db_session.commit()
    db_session.refresh(conversation)

    # Simulate LangGraph recognizing STOP.
    process_message_mock = lambda state: {
        **state,
        "response": (
            "You have been unsubscribed from delivery notifications."
        ),
        "language": "english",
        "current_state": "opted_out",
        "is_opted_out": True,
        "requires_human": False,
        "action_confirmed": False,
    }

    monkeypatch.setattr(
        main_module,
        "process_message",
        process_message_mock,
    )

    # Mock TMS opt-out API.
    mock_opt_out = AsyncMock(
        return_value={
            "success": True,
            "status": "OPTED_OUT",
        }
    )

    monkeypatch.setattr(
        main_module.app.state.tms,
        "opt_out",
        mock_opt_out,
    )

    # 1. Customer sends STOP.
    response = client.post(
        f"/api/conversations/{conversation.id}/messages",
        json={"text": "STOP"},
    )

    assert response.status_code == 200
    assert response.json()["current_state"] == "opted_out"

    # 2. Verify TMS was called exactly once.
    mock_opt_out.assert_awaited_once()

    call_kwargs = mock_opt_out.await_args.kwargs
    assert call_kwargs["awb"] == awb
    assert call_kwargs["idempotency_key"]

    # 3. Verify local opt-out status.
    db_session.refresh(conversation)
    assert conversation.status == "opted_out"
    assert conversation.current_state == "opted_out"

    # 4. Verify action persistence.
    action = (
        db_session.query(Action)
        .filter(Action.conversation_id == conversation.id)
        .filter(Action.action_type == "opt_out")
        .one()
    )

    assert action.status == "success"

    # 5. Further customer messages must be rejected.
    blocked_response = client.post(
        f"/api/conversations/{conversation.id}/messages",
        json={"text": "Please reschedule my delivery."},
    )

    assert blocked_response.status_code == 409

    # 6. Ensure TMS was not called again.
    mock_opt_out.assert_awaited_once()

    print("Customer STOP detection: PASS")
    print("TMS opt-out API call: PASS")
    print("Opt-out action persistence: PASS")
    print("Future message blocking: PASS")

    # Cleanup.
    messages = (
        db_session.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .all()
    )

    for message in messages:
        db_session.delete(message)

    db_session.delete(action)
    db_session.delete(conversation)
    db_session.delete(shipment)
    db_session.commit()



def test_customer_abuse_closes_conversation_and_blocks_future_messages(
    client,
    db_session,
    monkeypatch,
):
    from uuid import uuid4

    awb = f"RF-PYTEST-ABUSE-{uuid4().hex[:8]}"

    shipment = Shipment(
        awb=awb,
        brand="RescueFlow Test",
        status="NDR",
        payment_mode="COD",
        cod_amount=500,
    )
    db_session.add(shipment)
    db_session.commit()
    db_session.refresh(shipment)

    conversation = Conversation(
        shipment_id=shipment.id,
        language="english",
        status="active",
        current_state="new",
        state_data={
            "awb": awb,
            "messages": [],
            "language": "english",
            "current_state": "new",
        },
    )
    db_session.add(conversation)
    db_session.commit()
    db_session.refresh(conversation)

    # Simulate the safety workflow detecting abusive language.
    def mock_process_message(state):
        return {
            **state,
            "response": (
                "We want to help resolve your delivery issue, "
                "but we cannot continue with abusive language. "
                "This automated conversation is now closed."
            ),
            "language": "english",
            "current_state": "abuse_closed",
            "is_abusive": True,
            "requires_human": False,
            "action_confirmed": False,
        }

    monkeypatch.setattr(
        main_module,
        "process_message",
        mock_process_message,
    )

    # First message: abusive language.
    response = client.post(
        f"/api/conversations/{conversation.id}/messages",
        json={"text": "You are a fucking idiot"},
    )

    assert response.status_code == 200
    assert response.json()["current_state"] == "abuse_closed"

    db_session.refresh(conversation)
    assert conversation.status == "abuse_closed"

    # Second message must be rejected.
    blocked_response = client.post(
        f"/api/conversations/{conversation.id}/messages",
        json={"text": "Please reschedule my delivery."},
    )

    assert blocked_response.status_code == 409
    assert conversation.status == "abuse_closed"

    print("Abuse detection and closure: PASS")
    print("Abuse status persistence: PASS")
    print("Future message blocking: PASS")

    # Clean up test records.
    messages = (
        db_session.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .all()
    )

    for message in messages:
        db_session.delete(message)

    db_session.delete(conversation)
    db_session.delete(shipment)
    db_session.commit()


def test_confirmed_prepaid_executes_tms_once(
    client,
    db_session,
    monkeypatch,
):
    from uuid import uuid4

    awb = f"RF-PYTEST-PREPAID-{uuid4().hex[:8]}"

    shipment = Shipment(
        awb=awb,
        brand="RescueFlow Test",
        status="NDR",
        payment_mode="COD",
        cod_amount=500,
    )
    db_session.add(shipment)
    db_session.commit()
    db_session.refresh(shipment)

    conversation = Conversation(
        shipment_id=shipment.id,
        language="english",
        status="active",
        current_state="awaiting_confirmation",
        state_data={
            "awb": awb,
            "messages": [],
            "language": "english",
            "current_state": "awaiting_confirmation",
        },
    )
    db_session.add(conversation)
    db_session.commit()
    db_session.refresh(conversation)

    def mock_process_message(state):
        return {
            **state,
            "response": "Processing your prepaid confirmation.",
            "language": "english",
            "current_state": "action_confirmed",
            "action_confirmed": True,
            "proposed_action": "prepaid",
            "requires_human": False,
            "missing_fields": [],
        }

    monkeypatch.setattr(
        main_module,
        "process_message",
        mock_process_message,
    )

    mock_tms_write = AsyncMock(
        return_value={
            "awb": awb,
            "payment_mode": "prepaid",
            "status": "NDR",
        }
    )

    monkeypatch.setattr(
        app.state.tms,
        "change_payment_mode",
        mock_tms_write,
    )

    response = client.post(
        f"/api/conversations/{conversation.id}/messages",
        json={"text": "Yes, convert to prepaid."},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["action_confirmed"] is True
    assert result["action_status"] == "success"
    assert result["current_state"] == "action_completed"
    assert "initiated" in result["response"].lower()
    assert "payment is still pending" in result["response"].lower()
    assert "payment completed" not in result["response"].lower()

    mock_tms_write.assert_awaited_once()

    action = (
        db_session.query(Action)
        .filter(Action.conversation_id == conversation.id)
        .first()
    )

    assert action is not None
    assert action.action_type == "prepaid"
    assert action.status == "success"

    db_session.refresh(conversation)
    assert conversation.current_state == "action_completed"

    print("Prepaid customer confirmation: PASS")
    print("Prepaid TMS writeback: PASS")
    print("Prepaid action persistence: PASS")
    print("Single TMS execution: PASS")

    messages = (
        db_session.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .all()
    )
    for message in messages:
        db_session.delete(message)

    db_session.delete(action)
    db_session.delete(conversation)
    db_session.delete(shipment)
    db_session.commit()


def test_prepaid_504_triggers_human_handover(
    client,
    db_session,
    monkeypatch,
):
    from uuid import uuid4

    awb = f"RF-PYTEST-PREPAID-504-{uuid4().hex[:8]}"

    shipment = Shipment(
        awb=awb,
        brand="RescueFlow Test",
        status="NDR",
        payment_mode="COD",
        cod_amount=500,
    )
    db_session.add(shipment)
    db_session.commit()
    db_session.refresh(shipment)

    conversation = Conversation(
        shipment_id=shipment.id,
        language="english",
        status="active",
        current_state="awaiting_confirmation",
        state_data={
            "awb": awb,
            "messages": [],
            "language": "english",
            "current_state": "awaiting_confirmation",
        },
    )
    db_session.add(conversation)
    db_session.commit()
    db_session.refresh(conversation)

    def mock_process_message(state):
        return {
            **state,
            "response": "Processing your confirmation.",
            "language": "english",
            "current_state": "action_confirmed",
            "action_confirmed": True,
            "proposed_action": "prepaid",
            "requires_human": False,
            "missing_fields": [],
        }

    monkeypatch.setattr(
        main_module,
        "process_message",
        mock_process_message,
    )

    request = httpx.Request(
        "POST",
        "https://example.com/payment-mode",
    )
    upstream_response = httpx.Response(
        504,
        request=request,
        text="Simulated CloudFront Gateway Timeout",
    )

    mock_tms_write = AsyncMock(
        side_effect=httpx.HTTPStatusError(
            "Simulated TMS 504",
            request=request,
            response=upstream_response,
        )
    )

    monkeypatch.setattr(
        app.state.tms,
        "change_payment_mode",
        mock_tms_write,
    )

    response = client.post(
        f"/api/conversations/{conversation.id}/messages",
        json={"text": "Yes, convert to prepaid."},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["current_state"] == "human_handover"
    assert result["requires_human"] is True
    assert result["action_status"] == "pending_verification"
    assert "couldn't verify" in result["response"].lower()
    assert "successfully changed" not in result["response"].lower()

    mock_tms_write.assert_awaited_once()

    db_session.refresh(conversation)
    assert conversation.status == "human_handover"

    action = (
        db_session.query(Action)
        .filter(Action.conversation_id == conversation.id)
        .first()
    )

    assert action is not None
    assert action.action_type == "prepaid"
    assert action.status == "pending_verification"

    print("Prepaid 504 handling: PASS")
    print("Prepaid human handover: PASS")
    print("No false success message: PASS")

    messages = (
        db_session.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .all()
    )
    for message in messages:
        db_session.delete(message)

    db_session.delete(action)
    db_session.delete(conversation)
    db_session.delete(shipment)
    db_session.commit()


def test_confirmed_rto_executes_tms_once(
    client,
    db_session,
    monkeypatch,
):
    from uuid import uuid4

    awb = f"RF-PYTEST-RTO-{uuid4().hex[:8]}"

    shipment = Shipment(
        awb=awb,
        brand="RescueFlow Test",
        status="NDR",
        payment_mode="COD",
        cod_amount=500,
    )
    db_session.add(shipment)
    db_session.commit()
    db_session.refresh(shipment)

    conversation = Conversation(
        shipment_id=shipment.id,
        language="english",
        status="active",
        current_state="awaiting_confirmation",
        state_data={
            "awb": awb,
            "messages": [],
            "language": "english",
            "current_state": "awaiting_confirmation",
        },
    )
    db_session.add(conversation)
    db_session.commit()
    db_session.refresh(conversation)

    def mock_process_message(state):
        return {
            **state,
            "response": "Processing your RTO confirmation.",
            "language": "english",
            "current_state": "action_confirmed",
            "action_confirmed": True,
            "proposed_action": "rto_request",
            "rto_reason": "Customer requested cancellation.",
            "requires_human": False,
            "missing_fields": [],
        }

    monkeypatch.setattr(
        main_module,
        "process_message",
        mock_process_message,
    )

    mock_tms_write = AsyncMock(
        return_value={
            "awb": awb,
            "status": "RTO_REQUESTED",
        }
    )

    monkeypatch.setattr(
        app.state.tms,
        "confirm_rto",
        mock_tms_write,
    )

    response = client.post(
        f"/api/conversations/{conversation.id}/messages",
        json={"text": "Yes, cancel the delivery."},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["action_confirmed"] is True
    assert result["action_status"] == "success"
    assert result["current_state"] == "action_completed"
    assert "successfully" in result["response"].lower()

    mock_tms_write.assert_awaited_once()

    action = (
        db_session.query(Action)
        .filter(Action.conversation_id == conversation.id)
        .first()
    )

    assert action is not None
    assert action.action_type == "rto"
    assert action.status == "success"

    db_session.refresh(conversation)
    assert conversation.current_state == "action_completed"

    print("RTO customer confirmation: PASS")
    print("RTO TMS writeback: PASS")
    print("RTO action persistence: PASS")
    print("Single TMS execution: PASS")

    messages = (
        db_session.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .all()
    )
    for message in messages:
        db_session.delete(message)

    db_session.delete(action)
    db_session.delete(conversation)
    db_session.delete(shipment)
    db_session.commit()


def test_rto_504_triggers_human_handover(
    client,
    db_session,
    monkeypatch,
):
    from uuid import uuid4

    awb = f"RF-PYTEST-RTO-504-{uuid4().hex[:8]}"

    shipment = Shipment(
        awb=awb,
        brand="RescueFlow Test",
        status="NDR",
        payment_mode="COD",
        cod_amount=500,
    )
    db_session.add(shipment)
    db_session.commit()
    db_session.refresh(shipment)

    conversation = Conversation(
        shipment_id=shipment.id,
        language="english",
        status="active",
        current_state="awaiting_confirmation",
        state_data={
            "awb": awb,
            "messages": [],
            "language": "english",
            "current_state": "awaiting_confirmation",
        },
    )
    db_session.add(conversation)
    db_session.commit()
    db_session.refresh(conversation)

    def mock_process_message(state):
        return {
            **state,
            "response": "Processing your RTO confirmation.",
            "language": "english",
            "current_state": "action_confirmed",
            "action_confirmed": True,
            "proposed_action": "rto_request",
            "rto_reason": "Customer requested cancellation.",
            "requires_human": False,
            "missing_fields": [],
        }

    monkeypatch.setattr(
        main_module,
        "process_message",
        mock_process_message,
    )

    request = httpx.Request(
        "POST",
        "https://example.com/rto",
    )
    upstream_response = httpx.Response(
        504,
        request=request,
        text="Simulated CloudFront Gateway Timeout",
    )

    mock_tms_write = AsyncMock(
        side_effect=httpx.HTTPStatusError(
            "Simulated TMS 504",
            request=request,
            response=upstream_response,
        )
    )

    monkeypatch.setattr(
        app.state.tms,
        "confirm_rto",
        mock_tms_write,
    )

    response = client.post(
        f"/api/conversations/{conversation.id}/messages",
        json={"text": "Yes, cancel the delivery."},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["current_state"] == "human_handover"
    assert result["requires_human"] is True
    assert result["action_status"] == "pending_verification"
    assert "couldn't verify" in result["response"].lower()
    assert "successfully" not in result["response"].lower()

    mock_tms_write.assert_awaited_once()

    db_session.refresh(conversation)
    assert conversation.status == "human_handover"

    action = (
        db_session.query(Action)
        .filter(Action.conversation_id == conversation.id)
        .first()
    )

    assert action is not None
    assert action.action_type == "rto"
    assert action.status == "pending_verification"

    print("RTO 504 handling: PASS")
    print("RTO human handover: PASS")
    print("No false success message: PASS")

    messages = (
        db_session.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .all()
    )
    for message in messages:
        db_session.delete(message)

    db_session.delete(action)
    db_session.delete(conversation)
    db_session.delete(shipment)
    db_session.commit()
