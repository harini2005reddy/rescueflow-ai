import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import backend.app.main as main
from backend.app.database.session import Base
from backend.app.models.ndr_polling_state import NDRPollingState
from backend.app.models.conversation import Conversation


class FakeTMS:
    def __init__(self):
        self.shipment_attempts = 0

    async def list_ndrs(self, **kwargs):
        return {
            "data": [
                {
                    "awb": "RETRY-TEST-001",
                    "reason_code": "Customer unavailable",
                    "customer": {
                        "name": "Test Customer",
                        "language": "english",
                    },
                }
            ],
            "next_page": None,
        }

    async def get_shipment(self, awb):
        self.shipment_attempts += 1

        if self.shipment_attempts == 1:
            raise RuntimeError("Simulated temporary TMS failure")

        return {
            "data": {
                "brand": "Test Brand",
                "status": "NDR",
                "payment_mode": "PREPAID",
            }
        }

    async def close(self):
        pass


def test_failed_ndr_is_retried_on_next_poll(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    TestSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    Base.metadata.create_all(bind=engine)

    monkeypatch.setattr(main, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(main.settings, "NDR_POLL_ADMIN_KEY", "test-key")
    monkeypatch.setattr(main.settings, "NDR_POLL_BATCH_SIZE", 5)
    monkeypatch.setattr(main.settings, "NDR_POLL_MAX_PAGES", 5)
    monkeypatch.setattr(main, "schedule_reminder", lambda *args, **kwargs: None)

    fake_tms = FakeTMS()

    try:
        with TestClient(main.app) as client:
            main.app.state.tms = fake_tms

            first = client.post(
                "/api/admin/ndr/poll",
                headers={"X-NDR-Admin-Key": "test-key"},
            )

            assert first.status_code == 200
            first_data = first.json()

            assert first_data["failed"] == 1
            assert first_data["created"] == 0
            assert first_data["next_record_index"] == 0

            with TestSessionLocal() as db:
                state = db.get(NDRPollingState, 1)
                assert state.next_record_index == 0
                assert state.last_status == "partial_failure"

            second = client.post(
                "/api/admin/ndr/poll",
                headers={"X-NDR-Admin-Key": "test-key"},
            )

            assert second.status_code == 200
            second_data = second.json()

            assert second_data["failed"] == 0
            assert second_data["created"] == 1
            assert fake_tms.shipment_attempts == 2

            with TestSessionLocal() as db:
                conversations = db.execute(
                    select(Conversation)
                ).scalars().all()

                assert len(conversations) == 1
                assert conversations[0].state_data["source"] == "automatic_ndr_poll"

    finally:
        engine.dispose()
