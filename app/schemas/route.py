from datetime import datetime

from pydantic import BaseModel


class Waypoint(BaseModel):
    latitude: float
    longitude: float
    name: str
    order: int


class RouteCreate(BaseModel):
    name: str
    description: str | None = None
    waypoints: list[Waypoint] | None = None
    vehicle_id: str | None = None   # human-readable vehicle_id (e.g. "bus_001")


class RouteResponse(BaseModel):
    id: str
    name: str
    description: str | None
    waypoints: list | None
    is_active: bool
    vehicle_id: str | None
    created_at: datetime

    model_config = {"from_attributes": True}
