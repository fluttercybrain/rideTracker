from typing import Any, Optional
from pydantic import BaseModel


class DriverChild(BaseModel):
    id: str
    name: str
    stop_id: str


class DriverAssignmentResponse(BaseModel):
    has_assignment: bool
    vehicle_id: Optional[str] = None
    vehicle_display_id: Optional[str] = None
    route_name: Optional[str] = None
    route_id: Optional[str] = None
    stop_count: int = 0
    passenger_count: int = 0
    stops: list[dict[str, Any]] = []
    children: list[DriverChild] = []


class ShiftStartResponse(BaseModel):
    vehicle_id: str
    started_at: str


class ShiftEndRequest(BaseModel):
    fix_count: int = 0
    notes: Optional[str] = None


class ShiftEndResponse(BaseModel):
    vehicle_id: str
    started_at: str
    ended_at: str
    duration_minutes: int
    fix_count: int
