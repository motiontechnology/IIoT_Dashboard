from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class TelemetryPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(min_length=1)
    timestamp: datetime
    frequencyHz: float
    currentA: float
    busVoltageV: float
    temperatureC: float
    rpm: float
