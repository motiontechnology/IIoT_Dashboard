import asyncio
import logging
import time

import httpx

from app.core.config import Settings
from app.schemas.telemetry import TelemetryPayload

logger: logging.Logger = logging.getLogger(__name__)


class N8nNotifier:
    def __init__(self, settings: Settings) -> None:
        self._webhook_url: str | None = (
            str(settings.n8n_webhook_url) if settings.n8n_webhook_url else None
        )
        self._cooldown_seconds: int = settings.alarm_cooldown_seconds
        self._client: httpx.AsyncClient = httpx.AsyncClient(timeout=10.0)
        self._last_alert_at: dict[str, float] = {}
        self._cooldown_lock: asyncio.Lock = asyncio.Lock()

    async def send_alarm(
        self,
        payload: TelemetryPayload,
        threshold_current_a: float,
    ) -> None:
        if self._webhook_url is None:
            logger.debug("n8n webhook is not configured; skipping alarm notification")
            return

        current_time: float = time.monotonic()
        async with self._cooldown_lock:
            last_alert_at: float | None = self._last_alert_at.get(payload.asset_id)
            if (
                last_alert_at is not None
                and current_time - last_alert_at < self._cooldown_seconds
            ):
                return
            self._last_alert_at[payload.asset_id] = current_time

        alert: dict[str, str | float] = {
            "event": "critical_overcurrent",
            "severity": "CRITICAL",
            "asset_id": payload.asset_id,
            "timestamp": payload.timestamp.isoformat(),
            "currentA": payload.currentA,
            "thresholdA": threshold_current_a,
        }
        try:
            response: httpx.Response = await self._client.post(
                self._webhook_url,
                json=alert,
            )
            response.raise_for_status()
        except httpx.HTTPError:
            logger.exception(
                "Failed to send overcurrent alert to n8n for asset %s",
                payload.asset_id,
            )

    async def close(self) -> None:
        await self._client.aclose()
