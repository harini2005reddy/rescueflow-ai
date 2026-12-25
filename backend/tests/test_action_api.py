
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.database.session import get_db
from backend.app.models.action import Action
from backend.app.models.shipment import Shipment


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
        "date": "2026-12-26",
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
