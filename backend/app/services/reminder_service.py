import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from backend.app.core.config import settings
from backend.app.database.session import SessionLocal
from backend.app.models.conversation import Conversation
from backend.app.models.message import Message
from backend.app.models.reminder import Reminder

logger = logging.getLogger(__name__)


def schedule_reminder(
    db,
    conversation_id: int,
) -> Reminder | None:
    """Create one pending reminder for a conversation."""

    existing = db.execute(
        select(Reminder).where(
            Reminder.conversation_id == conversation_id
        )
    ).scalar_one_or_none()

    if existing is not None:
        return existing

    now = datetime.now(timezone.utc)

    reminder = Reminder(
        conversation_id=conversation_id,
        message=(
            "Hello! We're following up about your delivery. "
            "Would you still like help arranging another delivery attempt?"
        ),
        status="pending",
        due_at=now + timedelta(
            seconds=settings.REMINDER_DELAY_SECONDS
        ),
    )

    db.add(reminder)
    db.commit()
    db.refresh(reminder)

    return reminder


def process_due_reminders() -> int:
    """
    Process due reminders once.

    This currently records simulated delivery only.
    It does not send WhatsApp messages.
    """

    if not settings.REMINDER_ENABLED:
        return 0

    processed = 0
    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        reminders = db.execute(
            select(Reminder)
            .where(
                Reminder.status == "pending",
                Reminder.due_at <= now,
            )
            .order_by(Reminder.due_at)
            .with_for_update(skip_locked=True)
            .limit(50)
        ).scalars().all()

        for reminder in reminders:
            conversation = db.execute(
                select(Conversation).where(
                    Conversation.id == reminder.conversation_id
                )
            ).scalar_one_or_none()

            if conversation is None:
                reminder.status = "skipped"
                processed += 1
                continue

            state = conversation.state_data or {}

            customer_replied = db.execute(
                select(Message.id)
                .where(
                    Message.conversation_id == conversation.id,
                    Message.role == "customer",
                )
                .limit(1)
            ).first() is not None

            ineligible = (
                conversation.status != "active"
                or conversation.current_state in {
                    "opted_out",
                    "human_handover",
                    "abuse_closed",
                    "action_completed",
                }
                or state.get("is_opted_out") is True
                or state.get("requires_human") is True
                or customer_replied
            )

            if ineligible:
                reminder.status = "skipped"
                processed += 1
                continue

            db.add(
                Message(
                    conversation_id=conversation.id,
                    role="assistant",
                    content=reminder.message,
                    language=conversation.language,
                )
            )

            reminder.status = "simulated"
            reminder.sent_at = now

            state = dict(state)
            state["reminder_sent"] = True
            state["reminder_delivery_status"] = "simulated"
            state["reminder_sent_at"] = now.isoformat()
            conversation.state_data = state

            processed += 1

        db.commit()

    if processed:
        logger.info(
            "Processed %s due reminders (simulated delivery).",
            processed,
        )

    return processed
