from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from backend.app.database.session import SessionLocal
from backend.app.models.shipment import Shipment
from backend.app.models.conversation import Conversation
from backend.app.models.message import Message
from backend.app.models.reminder import Reminder
from backend.app.services.reminder_service import (
    schedule_reminder,
    process_due_reminders,
)


@pytest.fixture
def test_conversation():
    db = SessionLocal()

    unique = uuid4().hex[:12].upper()

    shipment = Shipment(
        awb=f"RF-REM-{unique}",
        brand="Reminder Test",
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
        current_state="new",
        state_data={
            "is_opted_out": False,
            "requires_human": False,
        },
    )

    db.add(conversation)
    db.commit()
    db.refresh(conversation)

    conversation_id = conversation.id

    try:
        yield db, conversation_id
    finally:
        db.query(Reminder).filter(
            Reminder.conversation_id == conversation_id
        ).delete(synchronize_session=False)

        db.query(Message).filter(
            Message.conversation_id == conversation_id
        ).delete(synchronize_session=False)

        db.query(Conversation).filter(
            Conversation.id == conversation_id
        ).delete(synchronize_session=False)

        db.query(Shipment).filter(
            Shipment.id == shipment.id
        ).delete(synchronize_session=False)

        db.commit()
        db.close()


def make_reminder_due(db, conversation_id):
    reminder = schedule_reminder(db, conversation_id)
    reminder.due_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    return reminder


def test_reminder_is_created(test_conversation):
    db, conversation_id = test_conversation

    reminder = schedule_reminder(db, conversation_id)

    assert reminder is not None
    assert reminder.status == "pending"
    assert reminder.conversation_id == conversation_id


def test_duplicate_scheduling_creates_only_one_reminder(
    test_conversation,
):
    db, conversation_id = test_conversation

    first = schedule_reminder(db, conversation_id)
    second = schedule_reminder(db, conversation_id)

    count = db.query(Reminder).filter(
        Reminder.conversation_id == conversation_id
    ).count()

    assert first.id == second.id
    assert count == 1


def test_customer_reply_skips_reminder(test_conversation):
    db, conversation_id = test_conversation

    reminder = make_reminder_due(db, conversation_id)

    db.add(Message(
        conversation_id=conversation_id,
        role="customer",
        content="Please call me later.",
        language="english",
    ))
    db.commit()

    process_due_reminders()
    db.expire_all()

    reminder = db.query(Reminder).filter(
        Reminder.id == reminder.id
    ).first()

    assert reminder.status == "skipped"


def test_opted_out_conversation_skips_reminder(test_conversation):
    db, conversation_id = test_conversation

    reminder = make_reminder_due(db, conversation_id)

    conversation = db.query(Conversation).filter(
        Conversation.id == conversation_id
    ).first()

    conversation.status = "opted_out"
    conversation.current_state = "opted_out"
    conversation.state_data = {"is_opted_out": True}
    db.commit()

    process_due_reminders()
    db.expire_all()

    reminder = db.query(Reminder).filter(
        Reminder.id == reminder.id
    ).first()

    assert reminder.status == "skipped"


def test_human_handover_skips_reminder(test_conversation):
    db, conversation_id = test_conversation

    reminder = make_reminder_due(db, conversation_id)

    conversation = db.query(Conversation).filter(
        Conversation.id == conversation_id
    ).first()

    conversation.status = "human_handover"
    conversation.current_state = "human_handover"
    conversation.state_data = {"requires_human": True}
    db.commit()

    process_due_reminders()
    db.expire_all()

    reminder = db.query(Reminder).filter(
        Reminder.id == reminder.id
    ).first()

    assert reminder.status == "skipped"
