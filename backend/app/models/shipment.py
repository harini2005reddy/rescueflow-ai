
from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database.session import Base


class Shipment(Base):
    __tablename__ = "shipments"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )

    awb: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )

    brand: Mapped[str | None] = mapped_column(String(150))
    status: Mapped[str] = mapped_column(
        String(50), default="NDR", nullable=False
    )
    payment_mode: Mapped[str | None] = mapped_column(String(30))
    cod_amount: Mapped[int | None] = mapped_column(Integer)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    conversations: Mapped[list["Conversation"]] = relationship(
        back_populates="shipment",
        cascade="all, delete-orphan",
    )

    actions: Mapped[list["Action"]] = relationship(
        back_populates="shipment",
        cascade="all, delete-orphan",
    )
