import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import require_role
from app.models.trip import Trip, TripStatus
from app.models.user import User, UserRole
from app.modules.admin import service
from app.schemas.admin import (
    AdminDashboardResponse,
    AdminRouteCreate,
    AdminRouteResponse,
    AdminRouteUpdate,
    AdminVehicleCreate,
    AdminVehicleResponse,
    AdminVehicleUpdate,
    ChildCreate,
    ChildResponse,
    ChildUpdate,
    DriverCreate,
    ParentCreate,
    ProvisioningLogItem,
    UserListItem,
    UserUpdate,
)

router = APIRouter(prefix="/api/admin", tags=["School Admin"])

_school_admin = Depends(require_role(UserRole.school_admin))


# ── Dashboard ─────────────────────────────────────────────────────────────────

@router.get("/dashboard", response_model=AdminDashboardResponse)
async def admin_dashboard(
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    return await service.get_dashboard(admin, db)


# ── Vehicles ──────────────────────────────────────────────────────────────────

@router.get("/vehicles", response_model=list[AdminVehicleResponse])
async def list_vehicles(
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    vehicles = await service.list_vehicles(admin, db)
    return [
        AdminVehicleResponse(
            id=str(v.id),
            vehicle_id=v.vehicle_id,
            number_plate=v.number_plate,
            type=v.vehicle_type.value,
            capacity=v.capacity,
            status=v.status.value,
            school_id=str(v.school_id) if v.school_id else None,
            created_at=v.created_at,
        )
        for v in vehicles
    ]


@router.post("/vehicles", response_model=AdminVehicleResponse, status_code=201)
async def create_vehicle(
    payload: AdminVehicleCreate,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    v = await service.create_vehicle(payload, admin, db)
    return AdminVehicleResponse(
        id=str(v.id),
        vehicle_id=v.vehicle_id,
        number_plate=v.number_plate,
        type=v.vehicle_type.value,
        capacity=v.capacity,
        status=v.status.value,
        school_id=str(v.school_id) if v.school_id else None,
        created_at=v.created_at,
    )


@router.get("/vehicles/{vehicle_id}", response_model=AdminVehicleResponse)
async def get_vehicle(
    vehicle_id: str,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    v = await service.get_vehicle(vehicle_id, admin, db)
    return AdminVehicleResponse(
        id=str(v.id),
        vehicle_id=v.vehicle_id,
        number_plate=v.number_plate,
        type=v.vehicle_type.value,
        capacity=v.capacity,
        status=v.status.value,
        school_id=str(v.school_id) if v.school_id else None,
        created_at=v.created_at,
    )


@router.patch("/vehicles/{vehicle_id}", response_model=AdminVehicleResponse)
async def update_vehicle(
    vehicle_id: uuid.UUID,
    payload: AdminVehicleUpdate,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    v = await service.update_vehicle(vehicle_id, payload, admin, db)
    return AdminVehicleResponse(
        id=str(v.id),
        vehicle_id=v.vehicle_id,
        number_plate=v.number_plate,
        type=v.vehicle_type.value,
        capacity=v.capacity,
        status=v.status.value,
        school_id=str(v.school_id) if v.school_id else None,
        created_at=v.created_at,
    )


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("/routes", response_model=list[AdminRouteResponse])
async def list_routes(
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    pairs = await service.list_routes(admin, db)
    return [
        AdminRouteResponse(
            id=str(r.id),
            name=r.name,
            direction=r.direction.value,
            vehicle_id=vid,
            stop_sequence=r.stop_sequence,
            is_active=r.is_active,
            total_km=float(r.total_km) if r.total_km else None,
            est_duration_min=r.est_duration_min,
            created_at=r.created_at,
        )
        for r, vid in pairs
    ]


@router.post("/routes", response_model=AdminRouteResponse, status_code=201)
async def create_route(
    payload: AdminRouteCreate,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    route, vid = await service.create_route(payload, admin, db)
    return AdminRouteResponse(
        id=str(route.id),
        name=route.name,
        direction=route.direction.value,
        vehicle_id=vid,
        stop_sequence=route.stop_sequence,
        is_active=route.is_active,
        total_km=float(route.total_km) if route.total_km else None,
        est_duration_min=route.est_duration_min,
        created_at=route.created_at,
    )


@router.get("/routes/{vehicle_id}", response_model=AdminRouteResponse)
async def get_route(
    vehicle_id: str,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    route, vid = await service.get_route_by_vehicle(vehicle_id, admin, db)
    return AdminRouteResponse(
        id=str(route.id),
        name=route.name,
        direction=route.direction.value,
        vehicle_id=vid,
        stop_sequence=route.stop_sequence,
        is_active=route.is_active,
        total_km=float(route.total_km) if route.total_km else None,
        est_duration_min=route.est_duration_min,
        created_at=route.created_at,
    )


@router.patch("/routes/{route_id}", response_model=AdminRouteResponse)
async def update_route(
    route_id: uuid.UUID,
    payload: AdminRouteUpdate,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    route, vid = await service.update_route(route_id, payload, admin, db)
    return AdminRouteResponse(
        id=str(route.id),
        name=route.name,
        direction=route.direction.value,
        vehicle_id=vid,
        stop_sequence=route.stop_sequence,
        is_active=route.is_active,
        total_km=float(route.total_km) if route.total_km else None,
        est_duration_min=route.est_duration_min,
        created_at=route.created_at,
    )


# ── Drivers ───────────────────────────────────────────────────────────────────

@router.get("/drivers", response_model=list[UserListItem])
async def list_drivers(
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    return await service.list_drivers(admin.school_id, db)


@router.post("/drivers", response_model=UserListItem, status_code=201)
async def create_driver(
    payload: DriverCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    ip = request.client.host if request.client else None
    return await service.create_driver(payload, admin, db, ip)


@router.patch("/drivers/{driver_id}", response_model=UserListItem)
async def update_driver(
    driver_id: uuid.UUID,
    payload: UserUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    ip = request.client.host if request.client else None
    return await service.update_driver(driver_id, payload, admin, db, ip)


@router.delete("/drivers/{driver_id}/suspend", response_model=UserListItem)
async def suspend_driver(
    driver_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    ip = request.client.host if request.client else None
    return await service.suspend_driver(driver_id, admin, db, ip)


# ── Parents ───────────────────────────────────────────────────────────────────

@router.get("/parents", response_model=list[UserListItem])
async def list_parents(
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    return await service.list_parents(admin.school_id, db)


@router.post("/parents", response_model=UserListItem, status_code=201)
async def create_parent(
    payload: ParentCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    ip = request.client.host if request.client else None
    return await service.create_parent(payload, admin, db, ip)


@router.patch("/parents/{parent_id}", response_model=UserListItem)
async def update_parent(
    parent_id: uuid.UUID,
    payload: UserUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    ip = request.client.host if request.client else None
    return await service.update_parent(parent_id, payload, admin, db, ip)


@router.delete("/parents/{parent_id}/suspend", response_model=UserListItem)
async def suspend_parent(
    parent_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    ip = request.client.host if request.client else None
    return await service.suspend_parent(parent_id, admin, db, ip)


# ── Children ──────────────────────────────────────────────────────────────────

@router.get("/children", response_model=list[ChildResponse])
async def list_children(
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    return await service.list_children(admin, db)


@router.post("/children", response_model=ChildResponse, status_code=201)
async def create_child(
    payload: ChildCreate,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    return await service.create_child(payload, admin, db)


@router.patch("/children/{child_id}", response_model=ChildResponse)
async def update_child(
    child_id: uuid.UUID,
    payload: ChildUpdate,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    return await service.update_child(child_id, payload, admin, db)


@router.delete("/children/{child_id}/suspend", response_model=ChildResponse)
async def suspend_child(
    child_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    return await service.suspend_child(child_id, admin, db)


# ── All users (merged view) ───────────────────────────────────────────────────

@router.get("/users", response_model=list[UserListItem])
async def list_users(
    role: Optional[str] = Query(None, description="Filter by role: driver | parent"),
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    return await service.list_users(admin.school_id, db, role_filter=role)


# ── Password reset ────────────────────────────────────────────────────────────

@router.post("/users/{user_id}/reset-password")
async def reset_user_password(
    user_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    ip = request.client.host if request.client else None
    result = await service.reset_password(user_id, admin, db, ip)
    return result


# ── Provisioning log ──────────────────────────────────────────────────────────

@router.get("/provisioning-log", response_model=list[ProvisioningLogItem])
async def provisioning_log(
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    return await service.get_provisioning_log(admin.school_id, db)


# ── Trips ─────────────────────────────────────────────────────────────────────

@router.get("/trips")
async def list_trips(
    status: Optional[str] = Query(None, description="Filter by status: active|completed|incident|cancelled"),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    admin: User = _school_admin,
):
    from app.models.vehicle import Vehicle
    q = (
        select(Trip, Vehicle)
        .join(Vehicle, Trip.vehicle_id == Vehicle.id)
        .where(Vehicle.school_id == admin.school_id)
        .order_by(Trip.created_at.desc())
        .limit(limit)
    )
    if status:
        try:
            q = q.where(Trip.status == TripStatus(status))
        except ValueError:
            pass
    result = await db.execute(q)
    rows = result.all()
    return [
        {
            "id": str(t.id),
            "vehicle_id": str(t.vehicle_id),
            "vehicle_number_plate": v.number_plate,
            "route_id": str(t.route_id),
            "driver_id": str(t.driver_id),
            "start_time": t.start_time.isoformat() if t.start_time else None,
            "end_time": t.end_time.isoformat() if t.end_time else None,
            "status": t.status.value,
            "distance_km": float(t.distance_km) if t.distance_km else None,
            "avg_speed_kmph": float(t.avg_speed_kmph) if t.avg_speed_kmph else None,
            "children_boarded": t.children_boarded,
            "children_absent": t.children_absent,
            "created_at": t.created_at.isoformat(),
        }
        for t, v in rows
    ]
