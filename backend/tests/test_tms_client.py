import httpx
import pytest
from unittest.mock import AsyncMock

from backend.app.integrations.tms_client import TMSClient


def make_response(status, method, url, data, headers=None):
    return httpx.Response(
        status,
        json=data,
        headers=headers,
        request=httpx.Request(method, url),
    )


@pytest.mark.asyncio
async def test_get_retries_after_503(monkeypatch):
    tms = TMSClient()
    tms._min_request_interval = 0
    url = "https://tms.test/v1/ndr"

    mock_request = AsyncMock(side_effect=[
        make_response(503, "GET", url, {"error": "temporary"}),
        make_response(200, "GET", url, {"data": []}),
    ])
    monkeypatch.setattr(tms.client, "request", mock_request)

    try:
        result = await tms._request("GET", "/v1/ndr")
        assert result == {"data": []}
        assert mock_request.await_count == 2
        print("GET retry after 503: PASS")
    finally:
        await tms.close()


@pytest.mark.asyncio
async def test_post_retries_with_same_idempotency_key(monkeypatch):
    tms = TMSClient()
    tms._min_request_interval = 0
    url = "https://tms.test/v1/shipments/TEST-AWB/reattempt"

    mock_request = AsyncMock(side_effect=[
        make_response(504, "POST", url, {"error": "gateway timeout"}),
        make_response(200, "POST", url, {"status": "scheduled"}),
    ])
    monkeypatch.setattr(tms.client, "request", mock_request)

    try:
        result = await tms._request(
            "POST",
            "/v1/shipments/TEST-AWB/reattempt",
            json={"date": "2026-12-28", "slot": "afternoon"},
            idempotency_key="test-idempotency-123",
        )

        assert result == {"status": "scheduled"}
        assert mock_request.await_count == 2

        for call in mock_request.await_args_list:
            assert call.kwargs["headers"]["Idempotency-Key"] == (
                "test-idempotency-123"
            )

        print("POST retry with same idempotency key: PASS")
    finally:
        await tms.close()


@pytest.mark.asyncio
async def test_post_without_idempotency_key_does_not_retry(monkeypatch):
    tms = TMSClient()
    tms._min_request_interval = 0
    url = "https://tms.test/v1/shipments/TEST-AWB/reattempt"

    mock_request = AsyncMock(
        return_value=make_response(
            500, "POST", url, {"error": "server failure"}
        )
    )
    monkeypatch.setattr(tms.client, "request", mock_request)

    try:
        with pytest.raises(httpx.HTTPStatusError):
            await tms._request(
                "POST",
                "/v1/shipments/TEST-AWB/reattempt",
                json={"date": "2026-12-28"},
            )

        assert mock_request.await_count == 1
        print("Unsafe POST retry prevention: PASS")
    finally:
        await tms.close()


@pytest.mark.asyncio
async def test_get_retries_after_network_timeout(monkeypatch):
    tms = TMSClient()
    tms._min_request_interval = 0
    url = "https://tms.test/v1/shipments/TEST-AWB"

    mock_request = AsyncMock(side_effect=[
        httpx.ReadTimeout(
            "Simulated timeout",
            request=httpx.Request("GET", url),
        ),
        make_response(200, "GET", url, {"awb": "TEST-AWB"}),
    ])
    monkeypatch.setattr(tms.client, "request", mock_request)

    try:
        result = await tms._request(
            "GET",
            "/v1/shipments/TEST-AWB",
        )

        assert result == {"awb": "TEST-AWB"}
        assert mock_request.await_count == 2
        print("GET network timeout retry: PASS")
    finally:
        await tms.close()


@pytest.mark.asyncio
async def test_get_retries_after_429_rate_limit(monkeypatch):
    tms = TMSClient()
    tms._min_request_interval = 0
    url = "https://tms.test/v1/ndr"

    mock_request = AsyncMock(side_effect=[
        make_response(
            429,
            "GET",
            url,
            {"error": "rate limited"},
            headers={"Retry-After": "1"},
        ),
        make_response(200, "GET", url, {"data": []}),
    ])
    monkeypatch.setattr(tms.client, "request", mock_request)

    try:
        result = await tms._request("GET", "/v1/ndr")

        assert result == {"data": []}
        assert mock_request.await_count == 2
        print("GET HTTP 429 rate-limit retry: PASS")
    finally:
        await tms.close()


@pytest.mark.asyncio
async def test_get_all_open_ndrs_collects_multiple_pages(monkeypatch):
    tms = TMSClient()

    mock_list = AsyncMock(side_effect=[
        {
            "data": [{"ndr_id": "NDR-001"}, {"ndr_id": "NDR-002"}],
            "next_page": 2,
        },
        {
            "data": [{"ndr_id": "NDR-003"}],
            "next_page": None,
        },
    ])
    monkeypatch.setattr(tms, "list_ndrs", mock_list)

    try:
        result = await tms.get_all_open_ndrs()

        assert [item["ndr_id"] for item in result] == [
            "NDR-001", "NDR-002", "NDR-003"
        ]
        assert mock_list.await_count == 2
        assert mock_list.await_args_list[0].kwargs["page"] == 1
        assert mock_list.await_args_list[1].kwargs["page"] == 2
        print("TMS pagination: PASS")
    finally:
        await tms.close()
