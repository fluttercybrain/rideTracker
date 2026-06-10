from datetime import datetime

from pydantic import BaseModel, field_validator


class LocationPayload(BaseModel):
    """GPS fix sent by the driver app."""

    vehicleId: str
    latitude: float
    longitude: float
    accuracy: float          # metres — fixes worse than MAX_ACCURACY_METERS are rejected
    speed: float | None = None    # m/s
    heading: float | None = None  # degrees 0-359
    timestamp: datetime

    @field_validator("latitude")
    @classmethod
    def _lat(cls, v: float) -> float:
        if not (-90 <= v <= 90):
            raise ValueError("latitude must be in [-90, 90]")
        return v

    @field_validator("longitude")
    @classmethod
    def _lng(cls, v: float) -> float:
        if not (-180 <= v <= 180):
            raise ValueError("longitude must be in [-180, 180]")
        return v

    @field_validator("accuracy")
    @classmethod
    def _accuracy(cls, v: float) -> float:
        if v < 0:
            raise ValueError("accuracy cannot be negative")
        return v


class LocationAcceptedResponse(BaseModel):
    status: str          # "ok" | "skipped"
    vehicleId: str
    reason: str | None = None
    published: bool = False


class LatestLocationResponse(BaseModel):
    """Snapshot of the last known position for a vehicle."""

    vehicleId: str
    latitude: float
    longitude: float
    accuracy: float | None
    speed: float | None
    heading: float | None
    timestamp: str
    source: str = "cache"   # "cache" (Redis) or "database"
