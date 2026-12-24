import asyncio
import time
from typing import Any

import httpx

from backend.app.core.config import settings
class TMSClient:

    def __init__(self) -> None:
        self.client = httpx.AsyncClient(
            base_url=settings.TMS_BASE_URL.rstrip("/"),
            headers={
                "Authorization": f"Bearer {settings.TMS_API_KEY}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            timeout=settings.TMS_TIMEOUT,
        )

        self._rate_lock = asyncio.Lock()
        self._last_request_at = 0.0
        self._min_request_interval = 2.1
    async def close(self) -> None:
        await self.client.aclose()