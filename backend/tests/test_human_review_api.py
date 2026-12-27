from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.database.session import get_db
from backend.app.models.shipment import Shipment
from backend.app.models.conversation import Conversation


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


def create_test_conversation(db):
    suffix = uuid4().hex[:12].upper()

    shipment = Shipment(
        awb=f"RF-HUMAN-{suffix}",
        brand="RescueFlow Test",
        status="NDR",
        payment_mode="COD",
        cod_amount=500,
    )
    db.add(shipment)
    db.flush()

    conversation = Conversation(
        shipment_id=shipment.id,
        language="english",
        status="active",
        current_state="active",
        state_data={
            "customer_name": "Test Customer",
            "messages": [],
        },
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)

    return conversation


def test_conversation_list(client, db_session):
    conversation = create_test_conversation(db_session)

    response = client.get("/api/conversations")

    assert response.status_code == 200
    data = response.json()

    assert "items" in data
    assert any(
        item["conversation_id"] == conversation.id
        for item in data["items"]
    )


def test_human_takeover_reply_and_resume(client, db_session):
    conversation = create_test_conversation(db_session)
    conversation_id = conversation.id

    # Take over the conversation.
    takeover = client.post(
        f"/api/conversations/{conversation_id}/takeover",
        json={"agent_name": "Test Agent"},
    )

    assert takeover.status_code == 200
    assert takeover.json()["status"] == "human_handover"
    assert takeover.json()["assigned_to"] == "Test Agent"

    # Send a human agent reply.
    reply = client.post(
        f"/api/conversations/{conversation_id}/human-messages",
        json={
            "text": "I am checking your delivery issue.",
            "agent_name": "Test Agent",
        },
    )

    assert reply.status_code == 200
    assert reply.json()["message"]["role"] == "agent"

    # Confirm the message is persisted.
    detail = client.get(
        f"/api/conversations/{conversation_id}"
    )

    assert detail.status_code == 200
    messages = detail.json()["messages"]

    assert any(
        message["role"] == "agent"
        and message["content"] == "I am checking your delivery issue."
        for message in messages
    )

    # Resume AI handling.
    resume = client.post(
        f"/api/conversations/{conversation_id}/resume"
    )

    assert resume.status_code == 200
    assert resume.json()["status"] == "active"

    detail = client.get(
        f"/api/conversations/{conversation_id}"
    )

    assert detail.json()["status"] == "active"


def test_agent_reply_rejected_without_takeover(client, db_session):
    conversation = create_test_conversation(db_session)

    response = client.post(
        f"/api/conversations/{conversation.id}/human-messages",
        json={
            "text": "Hello, I can help.",
            "agent_name": "Test Agent",
        },
    )

    assert response.status_code == 409


def test_takeover_unknown_conversation_returns_404(client):
    response = client.post(
        "/api/conversations/999999999/takeover",
        json={"agent_name": "Test Agent"},
    )

    assert response.status_code == 404


def test_shipment_timeline_includes_multiple_conversations(client, db_session):
    from backend.app.models.message import Message

    first = create_test_conversation(db_session)
    second = Conversation(
        shipment_id=first.shipment_id,
        language="hindi",
        status="human_handover",
        current_state="human_handover",
        state_data={"customer_name": "Second Customer"},
    )
    db_session.add(second)
    db_session.flush()

    db_session.add_all([
        Message(
            conversation_id=first.id,
            role="customer",
            content="Please retry delivery.",
        ),
        Message(
            conversation_id=second.id,
            role="agent",
            content="We are checking the delivery.",
        ),
    ])
    db_session.commit()

    response = client.get(
        f"/api/shipments/{first.shipment.awb}/timeline"
    )

    assert response.status_code == 200
    data = response.json()

    assert data["awb"] == first.shipment.awb
    assert data["total"] == 5

    conversation_ids = {
        event["id"]
        for event in data["events"]
        if event["event_type"] == "conversation"
    }
    assert f"conversation-{first.id}" in conversation_ids
    assert f"conversation-{second.id}" in conversation_ids

    message_roles = {
        event["title"]
        for event in data["events"]
        if event["event_type"] == "message"
    }
    assert "Customer message" in message_roles
    assert "Human agent reply" in message_roles


def test_shipment_timeline_includes_action_without_conversation(
    client, db_session
):
    from backend.app.models.action import Action

    conversation = create_test_conversation(db_session)

    action = Action(
        shipment_id=conversation.shipment_id,
        conversation_id=None,
        action_type="reattempt",
        status="success",
        request_data={"date": "2026-12-28"},
        response_data={"status": "REATTEMPT_SCHEDULED"},
    )
    db_session.add(action)
    db_session.commit()

    response = client.get(
        f"/api/shipments/{conversation.shipment.awb}/timeline"
    )

    assert response.status_code == 200
    events = response.json()["events"]

    assert any(
        event["id"] == f"action-{action.id}"
        and event["status"] == "success"
        for event in events
    )


def test_shipment_timeline_is_chronological(client, db_session):
    from backend.app.models.message import Message

    conversation = create_test_conversation(db_session)

    db_session.add(
        Message(
            conversation_id=conversation.id,
            role="customer",
            content="Where is my shipment?",
        )
    )
    db_session.commit()

    response = client.get(
        f"/api/shipments/{conversation.shipment.awb}/timeline"
    )

    assert response.status_code == 200
    events = response.json()["events"]

    timestamps = [
        event["created_at"]
        for event in events
        if event["created_at"] is not None
    ]

    assert timestamps == sorted(timestamps)


def test_shipment_timeline_includes_action_statuses(client, db_session):
    from backend.app.models.action import Action

    conversation = create_test_conversation(db_session)

    db_session.add_all([
        Action(
            shipment_id=conversation.shipment_id,
            conversation_id=conversation.id,
            action_type="reattempt",
            status="success",
        ),
        Action(
            shipment_id=conversation.shipment_id,
            conversation_id=None,
            action_type="address_update",
            status="failed",
        ),
        Action(
            shipment_id=conversation.shipment_id,
            conversation_id=None,
            action_type="prepaid",
            status="pending_verification",
        ),
    ])
    db_session.commit()

    response = client.get(
        f"/api/shipments/{conversation.shipment.awb}/timeline"
    )

    assert response.status_code == 200

    action_statuses = {
        event["status"]
        for event in response.json()["events"]
        if event["event_type"] == "action"
    }

    assert {"success", "failed", "pending_verification"} <= action_statuses


def test_shipment_timeline_unknown_awb_returns_404(client):
    response = client.get(
        "/api/shipments/RF-UNKNOWN-TIMELINE-999/timeline"
    )

    assert response.status_code == 404
