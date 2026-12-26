
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models.action import Action


class ActionService:

    @staticmethod
    def get_by_idempotency_key(
        db: Session,
        idempotency_key: str,
    ) -> Action | None:
        statement = select(Action).where(
            Action.idempotency_key == idempotency_key
        )
        return db.execute(statement).scalar_one_or_none()

    @staticmethod
    def create_or_get_action(
        db: Session,
        *,
        shipment_id: int,
        conversation_id: int | None,
        action_type: str,
        idempotency_key: str,
        request_data: dict[str, Any],
    ) -> tuple[Action, bool]:
        """Return an existing action or create a pending action."""

        existing = ActionService.get_by_idempotency_key(
            db, idempotency_key
        )

        if existing is not None:
            return existing, False

        action = Action(
            shipment_id=shipment_id,
            conversation_id=conversation_id,
            action_type=action_type,
            status="pending",
            idempotency_key=idempotency_key,
            request_data=request_data,
        )

        db.add(action)

        try:
            db.commit()
            db.refresh(action)
            return action, True

        except IntegrityError:
            db.rollback()

            existing = ActionService.get_by_idempotency_key(
                db, idempotency_key
            )

            if existing is not None:
                return existing, False

            raise

    @staticmethod
    def mark_success(
        db: Session,
        action: Action,
        response_data: dict[str, Any],
    ) -> Action:
        action.status = "success"
        action.response_data = response_data
        action.error_message = None

        db.commit()
        db.refresh(action)
        return action

    @staticmethod
    def mark_failed(
        db: Session,
        action: Action,
        error_message: str,
    ) -> Action:
        action.status = "failed"
        action.error_message = error_message[:2000]

        db.commit()
        db.refresh(action)
        return action

    @staticmethod
    def mark_pending_verification(
        db: Session,
        action: Action,
        error_message: str,
    ) -> Action:
        """Record an uncertain upstream outcome requiring reconciliation."""

        action.status = "pending_verification"
        action.error_message = error_message[:2000]

        db.commit()
        db.refresh(action)
        return action
