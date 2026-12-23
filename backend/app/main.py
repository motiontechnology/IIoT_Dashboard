import asyncio
import logging
from collections import deque
from contextlib import asynccontextmanager
from typing import Annotated, AsyncGenerator

import aiomqtt
import asyncpg
from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.schemas.telemetry import TelemetryPayload
from app.services.n8n_notifier import N8nNotifier
from app.services.ws_manager import WebSocketManager

logger: logging.Logger = logging.getLogger(__name__)

MAX_HISTORY_POINTS: int = 30
MQTT_RETRY_DELAY_SECONDS: int = 2

RATED_CURRENTS_A: dict[str, float] = {
    "vfd-veikong-01": 18.5,
    "plc-s7-1200": 12.0,
    "vfd-veikong-02": 24.0,
}
telemetry_history: dict[str, deque[TelemetryPayload]] = {}
websocket_manager: WebSocketManager = WebSocketManager()
notification_tasks: set[asyncio.Task[None]] = set()


def cache_telemetry(payload: TelemetryPayload) -> None:
    asset_history = telemetry_history.setdefault(
        payload.asset_id,
        deque(maxlen=MAX_HISTORY_POINTS),
    )
    asset_history.append(payload)


async def persist_telemetry(pool: asyncpg.Pool, payload: TelemetryPayload) -> None:
    await pool.execute(
        """
        INSERT INTO telemetry (
            time,
            asset_id,
            frequency_hz,
            current_a,
            bus_voltage_v,
            temperature_c,
            rpm
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7)
        """,
        payload.timestamp,
        payload.asset_id,
        payload.frequencyHz,
        payload.currentA,
        payload.busVoltageV,
        payload.temperatureC,
        payload.rpm,
    )


def observe_notification_task(task: asyncio.Task[None]) -> None:
    notification_tasks.discard(task)
    if task.cancelled():
        return

    error: BaseException | None = task.exception()
    if error is not None:
        logger.error(
            "Unexpected error while notifying n8n",
            exc_info=(type(error), error, error.__traceback__),
        )


def schedule_alarm_notification(
    notifier: N8nNotifier,
    payload: TelemetryPayload,
    threshold_current_a: float,
) -> None:
    task: asyncio.Task[None] = asyncio.create_task(
        notifier.send_alarm(payload, threshold_current_a),
        name=f"n8n-alarm-{payload.asset_id}",
    )
    notification_tasks.add(task)
    task.add_done_callback(observe_notification_task)


async def listen_for_telemetry(
    pool: asyncpg.Pool,
    notifier: N8nNotifier,
    config: Settings,
) -> None:
    mqtt_password: str = config.mqtt_password.get_secret_value()
    while True:
        try:
            async with aiomqtt.Client(
                hostname=config.mqtt_host,
                port=config.mqtt_port,
                username=config.mqtt_username,
                password=mqtt_password,
            ) as client:
                await client.subscribe(config.mqtt_topic_filter)
                logger.info("Subscribed to MQTT topic filter %s", config.mqtt_topic_filter)

                async for message in client.messages:
                    try:
                        payload = TelemetryPayload.model_validate_json(message.payload)
                    except ValidationError as error:
                        logger.warning("Ignoring invalid telemetry payload: %s", error)
                        continue

                    cache_telemetry(payload)
                    await websocket_manager.broadcast(
                        payload.asset_id,
                        payload.model_dump(mode="json"),
                    )
                    rated_current_a: float | None = RATED_CURRENTS_A.get(payload.asset_id)
                    if (
                        rated_current_a is not None
                        and payload.currentA > rated_current_a * 1.15
                    ):
                        schedule_alarm_notification(
                            notifier,
                            payload,
                            rated_current_a * 1.15,
                        )

                    try:
                        await persist_telemetry(pool, payload)
                    except (asyncpg.PostgresError, OSError, TimeoutError) as error:
                        logger.error(
                            "Failed to persist telemetry for asset %s: %s",
                            payload.asset_id,
                            error,
                        )
        except (aiomqtt.MqttError, OSError) as error:
            logger.warning(
                "MQTT connection unavailable (%s); retrying in %s seconds",
                error,
                MQTT_RETRY_DELAY_SECONDS,
            )
            await asyncio.sleep(MQTT_RETRY_DELAY_SECONDS)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    pool: asyncpg.Pool = await asyncpg.create_pool(dsn=str(settings.db_dsn))
    notifier: N8nNotifier = N8nNotifier(settings)
    listener_task = asyncio.create_task(
        listen_for_telemetry(pool, notifier, settings),
        name="mqtt-telemetry-listener",
    )
    try:
        yield
    finally:
        listener_task.cancel()
        try:
            await listener_task
        except asyncio.CancelledError:
            logger.info("MQTT telemetry listener stopped")
        pending_notifications: tuple[asyncio.Task[None], ...] = tuple(notification_tasks)
        if pending_notifications:
            await asyncio.gather(*pending_notifications, return_exceptions=True)
        await notifier.close()
        await pool.close()

app: FastAPI = FastAPI(title="MotionTech IIoT Telemetry API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get(
    "/api/v1/assets/{asset_id}/history",
    response_model=list[TelemetryPayload],
)
async def get_asset_history(
    asset_id: str,
    limit: Annotated[int, Query(ge=1, le=MAX_HISTORY_POINTS)] = MAX_HISTORY_POINTS,
) -> list[TelemetryPayload]:
    return list(telemetry_history.get(asset_id, deque[TelemetryPayload]()))[-limit:]


@app.websocket("/ws/telemetry/{asset_id}")
async def telemetry_websocket(websocket: WebSocket, asset_id: str) -> None:
    await websocket_manager.connect(asset_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        websocket_manager.disconnect(asset_id, websocket)
