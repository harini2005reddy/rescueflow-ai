
import asyncio
import time
from typing import Any

import httpx

from backend.app.core.config import settings


class TMSClient:
    """
    Client for communicating with the Delivery TMS API.
    Supports configurable API keys, retries, rate limiting,
    pagination, and idempotent writes.
    """

    def __init__(self, api_key: str | None = None) -> None:
        self.client = httpx.AsyncClient(
            base_url=settings.TMS_BASE_URL.rstrip("/"),
            headers={
                "Authorization": f"Bearer {api_key or settings.TMS_API_KEY}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            timeout=settings.TMS_TIMEOUT,
        )

        # Rate limiting configuration
        self._rate_lock = asyncio.Lock()
        self._last_request_at = 0.0
        self._min_request_interval = 2.1

    async def close(self) -> None:
        """Close the HTTP client."""
        await self.client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        json: dict | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:

        headers = {}

        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        # Retry GET requests and writes with idempotency keys only.
        retryable = (
            method.upper() == "GET"
            or idempotency_key is not None
        )

        for attempt in range(settings.TMS_MAX_RETRIES):
            try:
                # Enforce request spacing.
                async with self._rate_lock:
                    elapsed = (
                        time.monotonic() - self._last_request_at
                    )

                    wait_time = (
                        self._min_request_interval - elapsed
                    )

                    if wait_time > 0:
                        await asyncio.sleep(wait_time)

                    self._last_request_at = time.monotonic()

                    response = await self.client.request(
                        method=method,
                        url=path,
                        params=params,
                        json=json,
                        headers=headers,
                    )

                # Handle HTTP 429.
                if response.status_code == 429:
                    retry_after = response.headers.get(
                        "Retry-After", "2"
                    )

                    try:
                        wait_seconds = max(
                            1, min(float(retry_after), 60)
                        )
                    except ValueError:
                        wait_seconds = 2

                    if attempt == settings.TMS_MAX_RETRIES - 1:
                        response.raise_for_status()

                    await asyncio.sleep(wait_seconds)
                    continue

                # Handle temporary server failures.
                if response.status_code >= 500 and retryable:
                    if attempt == settings.TMS_MAX_RETRIES - 1:
                        response.raise_for_status()

                    await asyncio.sleep(2 ** attempt)
                    continue

                response.raise_for_status()

                if not response.content:
                    return {}

                return response.json()

            except (
                httpx.TimeoutException,
                httpx.NetworkError,
            ):
                if (
                    not retryable
                    or attempt == settings.TMS_MAX_RETRIES - 1
                ):
                    raise

                await asyncio.sleep(2 ** attempt)

        raise RuntimeError(
            "TMS request failed after maximum retries"
        )

    # ----------------------------------
    # NDR OPERATIONS
    # ----------------------------------

    async def list_ndrs(
        self,
        status: str = "open",
        page: int = 1,
        per_page: int = 50,
        awb: str | None = None,
    ) -> dict[str, Any]:
        """Retrieve one page of NDR records, optionally filtered by AWB."""

        params = {
            "status": status,
            "page": page,
            "per_page": per_page,
        }

        if awb:
            params["awb"] = awb

        return await self._request(
            "GET",
            "/v1/ndr",
            params=params,
        )

    async def get_all_open_ndrs(self) -> list[dict[str, Any]]:
        """Retrieve all open NDR records using pagination."""

        all_ndrs: list[dict[str, Any]] = []
        page = 1

        while True:
            result = await self.list_ndrs(
                status="open",
                page=page,
                per_page=50,
            )

            all_ndrs.extend(result.get("data", []))

            next_page = result.get("next_page")

            if next_page is None:
                break

            page = next_page

        return all_ndrs

    # ----------------------------------
    # SHIPMENT OPERATIONS
    # ----------------------------------

    async def get_shipment(
        self,
        awb: str,
    ) -> dict[str, Any]:
        """Retrieve shipment details by AWB."""

        return await self._request(
            "GET",
            f"/v1/shipments/{awb}",
        )

    # ----------------------------------
    # DELIVERY REATTEMPT
    # ----------------------------------

    async def schedule_reattempt(
        self,
        awb: str,
        date: str,
        slot: str,
        note: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Schedule another delivery attempt."""

        return await self._request(
            "POST",
            f"/v1/shipments/{awb}/reattempt",
            json={
                "date": date,
                "slot": slot,
                "note": note,
            },
            idempotency_key=idempotency_key,
        )

    # ----------------------------------
    # ADDRESS UPDATE
    # ----------------------------------

    async def update_address(
        self,
        awb: str,
        line1: str,
        landmark: str,
        city: str,
        pincode: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Update shipment delivery address."""

        return await self._request(
            "POST",
            f"/v1/shipments/{awb}/address",
            json={
                "line1": line1,
                "landmark": landmark,
                "city": city,
                "pincode": pincode,
            },
            idempotency_key=idempotency_key,
        )

    # ----------------------------------
    # PAYMENT MODE
    # ----------------------------------

    async def change_payment_mode(
        self,
        awb: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Initiate COD to prepaid conversion."""

        return await self._request(
            "POST",
            f"/v1/shipments/{awb}/payment-mode",
            json={
                "mode": "prepaid",
            },
            idempotency_key=idempotency_key,
        )

    # ----------------------------------
    # CUSTOMER OPT-OUT
    # ----------------------------------

    async def opt_out(
        self,
        awb: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Register customer opt-out."""

        return await self._request(
            "POST",
            f"/v1/shipments/{awb}/opt-out",
            json={},
            idempotency_key=idempotency_key,
        )

    # ----------------------------------
    # RETURN TO ORIGIN
    # ----------------------------------

    async def confirm_rto(
        self,
        awb: str,
        reason: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Confirm return to origin."""

        return await self._request(
            "POST",
            f"/v1/shipments/{awb}/rto",
            json={
                "reason": reason,
            },
            idempotency_key=idempotency_key,
        )

    # ----------------------------------
    # PINCODE SERVICEABILITY
    # ----------------------------------

    async def check_pincode(
        self,
        pincode: str,
    ) -> dict[str, Any]:
        """Check delivery serviceability for a pincode."""

        return await self._request(
            "GET",
            f"/v1/pincodes/{pincode}",
        )
