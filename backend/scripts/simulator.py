import asyncio
import random
from dataclasses import dataclass
from datetime import datetime, timezone

import aiomqtt

from app.core.config import settings
from app.schemas.telemetry import TelemetryPayload


@dataclass(frozen=True, slots=True)
class SimulatedAsset:
    asset_id: str
    topic: str
    rated_current_a: float


ASSETS: tuple[SimulatedAsset, ...] = (
    SimulatedAsset(
        asset_id="vfd-veikong-01",
        topic="motiontech/monterrey/line1/vfd01/telemetry",
        rated_current_a=18.5,
    ),
    SimulatedAsset(
        asset_id="plc-s7-1200",
        topic="motiontech/monterrey/line1/plc01/telemetry",
        rated_current_a=12.0,
    ),
    SimulatedAsset(
        asset_id="vfd-veikong-02",
        topic="motiontech/monterrey/hvac/vfd02/telemetry",
        rated_current_a=24.0,
    ),
)


def create_telemetry(asset: SimulatedAsset) -> TelemetryPayload:
    frequency_hz: float = random.uniform(59.8, 60.2)
    overcurrent: bool = random.random() < 0.02
    current_a: float = asset.rated_current_a * random.uniform(
        1.25 if overcurrent else 0.65,
        1.4 if overcurrent else 0.8,
    )

    return TelemetryPayload(
        asset_id=asset.asset_id,
        timestamp=datetime.now(timezone.utc),
        frequencyHz=round(frequency_hz, 2),
        currentA=round(current_a, 2),
        busVoltageV=round(random.uniform(535.0, 545.0), 1),
        temperatureC=round(
            random.uniform(75.0, 88.0) if overcurrent else random.uniform(42.0, 50.0),
            1,
        ),
        rpm=round((frequency_hz / 60.0) * 1750.0),
    )


async def run_simulator() -> None:
    mqtt_password: str = settings.mqtt_password.get_secret_value()
    async with aiomqtt.Client(
        hostname=settings.mqtt_host,
        port=settings.mqtt_port,
        username=settings.mqtt_username,
        password=mqtt_password,
    ) as client:
        while True:
            for asset in ASSETS:
                payload = create_telemetry(asset)
                await client.publish(asset.topic, payload.model_dump_json())
            await asyncio.sleep(1)


def main() -> None:
    asyncio.run(run_simulator())


if __name__ == "__main__":
    main()
