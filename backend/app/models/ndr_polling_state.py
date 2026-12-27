from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database.session import Base


class NDRPollingState(Base):
    __tablename__ = "ndr_polling_state"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    next_page: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
    )

    next_record_index: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    last_polled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    last_status: Mapped[str] = mapped_column(
        String(30),
        default="not_started",
        nullable=False,
    )

    records_created: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    records_skipped: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
