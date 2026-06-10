from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr

from app.models.vehicle import VehicleType


class DriverCreate(BaseModel):
    full_name: str
    phone: str
    email: Optional[EmailStr] = None
    vehicle_id: Optional[str] = None


class ParentCreate(BaseModel):
    full_name: str
    phone: str
    email: Optional[EmailStr] = None
    linked_vehicle_id: Optional[str] = None


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    vehicle_id: Optional[str] = None
    is_active: Optional[bool] = None


class UserListItem(BaseModel):
    id: UUID
    full_name: str
    email: Optional[str]
    phone: Optional[str]
    role: str
    school_id: Optional[UUID]
    is_active: bool
    invited_at: Optional[datetime]
    first_login_at: Optional[datetime]
    last_login_at: Optional[datetime]
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Vehicles ──────────────────────────────────────────────────────────────────

class AdminVehicleCreate(BaseModel):
    number_plate: str
    type: VehicleType
    capacity: int


class AdminVehicleUpdate(BaseModel):
    number_plate: Optional[str] = None
    type: Optional[VehicleType] = None
    capacity: Optional[int] = None
    status: Optional[str] = None
    driver_id: Optional[UUID] = None


class AdminVehicleResponse(BaseModel):
    id: str
    vehicle_id: str
    number_plate: str
    type: str
    capacity: int
    status: str
    school_id: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Routes ────────────────────────────────────────────────────────────────────

class AdminRouteStop(BaseModel):
    name: str
    lat: float
    lng: float
    arrival_time: Optional[str] = None


class AdminRouteCreate(BaseModel):
    name: str
    direction: str  # "AM" | "PM"
    vehicle_id: str
    stop_sequence: Optional[list[AdminRouteStop]] = None
    total_km: Optional[float] = None
    est_duration_min: Optional[int] = None


class AdminRouteUpdate(BaseModel):
    name: Optional[str] = None
    direction: Optional[str] = None
    polyline_json: Optional[dict] = None
    stop_sequence: Optional[list[dict]] = None
    total_km: Optional[float] = None
    est_duration_min: Optional[int] = None
    is_active: Optional[bool] = None


class AdminRouteResponse(BaseModel):
    id: str
    name: str
    direction: str
    vehicle_id: Optional[str]   # human-readable (e.g. "bus_001")
    stop_sequence: Optional[list]
    is_active: bool
    total_km: Optional[float]
    est_duration_min: Optional[int]
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Children ──────────────────────────────────────────────────────────────────

class ChildCreate(BaseModel):
    name: str
    vehicle_id: UUID
    stop_id: str
    parent_id: UUID


class ChildUpdate(BaseModel):
    name: Optional[str] = None
    vehicle_id: Optional[UUID] = None
    stop_id: Optional[str] = None
    parent_id: Optional[UUID] = None
    is_active: Optional[bool] = None


class ChildResponse(BaseModel):
    id: UUID
    name: str
    vehicle_id: UUID
    stop_id: str
    parent_id: UUID
    school_id: UUID
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Dashboard ─────────────────────────────────────────────────────────────────

class AdminDashboardResponse(BaseModel):
    total_vehicles: int
    active_drivers: int
    total_parents: int
    active_routes: int


# ── Provisioning log ──────────────────────────────────────────────────────────

class ProvisioningLogItem(BaseModel):
    id: UUID
    action: str
    actor_id: UUID
    actor_role: str
    target_user_id: Optional[UUID]
    target_role: Optional[str]
    school_id: Optional[UUID]
    ip_address: Optional[str]
    notes: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}
