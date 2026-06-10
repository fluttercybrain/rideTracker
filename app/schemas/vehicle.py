from datetime import datetime

from pydantic import BaseModel

from app.models.vehicle import VehicleType


class VehicleCreate(BaseModel):
    vehicle_id: str
    license_plate: str
    vehicle_type: VehicleType
    capacity: int | None = None


class VehicleResponse(BaseModel):
    id: str
    vehicle_id: str
    license_plate: str
    vehicle_type: str
    capacity: int | None
    status: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}
