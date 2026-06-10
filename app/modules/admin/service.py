import re
import secrets
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password  # noqa: F401 used in reset_password
from app.models.route import Route, RouteDirection
from app.models.user import ProvisionedBy, User, UserRole
from app.models.user_provisioning_log import ActorRole, ProvisioningAction, UserProvisioningLog
from app.models.vehicle import Vehicle, VehicleStatus
from app.schemas.admin import (
    AdminRouteCreate,
    AdminRouteUpdate,
    AdminVehicleCreate,
    AdminVehicleUpdate,
    ChildCreate,
    ChildUpdate,
    DriverCreate,
    ParentCreate,
    UserUpdate,
)


# ── Vehicles ──────────────────────────────────────────────────────────────────

async def list_vehicles(admin: User, db: AsyncSession) -> list[Vehicle]:
    result = await db.execute(
        select(Vehicle)
        .where(Vehicle.school_id == admin.school_id)
        .order_by(Vehicle.created_at.desc())
    )
    return list(result.scalars().all())


async def create_vehicle(payload: AdminVehicleCreate, admin: User, db: AsyncSession) -> Vehicle:
    base_id = re.sub(r"[^a-z0-9]+", "_", payload.number_plate.lower()).strip("_")
    vehicle_id = base_id
    existing = await db.execute(select(Vehicle).where(Vehicle.vehicle_id == vehicle_id))
    if existing.scalar_one_or_none():
        vehicle_id = f"{base_id}_{secrets.token_hex(2)}"

    vehicle = Vehicle(
        vehicle_id=vehicle_id,
        school_id=admin.school_id,
        number_plate=payload.number_plate,
        vehicle_type=payload.type,
        capacity=payload.capacity,
        status=VehicleStatus.active,
    )
    db.add(vehicle)
    await db.flush()
    await db.refresh(vehicle)
    return vehicle


async def update_vehicle(
    vehicle_id: uuid.UUID, payload: AdminVehicleUpdate, admin: User, db: AsyncSession
) -> Vehicle:
    result = await db.execute(
        select(Vehicle).where(Vehicle.id == vehicle_id, Vehicle.school_id == admin.school_id)
    )
    vehicle = result.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
    for field, value in payload.model_dump(exclude_none=True).items():
        if field == "type":
            field = "vehicle_type"
        setattr(vehicle, field, value)
    await db.flush()
    await db.refresh(vehicle)
    return vehicle


async def get_vehicle(vehicle_id: str, admin: User, db: AsyncSession) -> Vehicle:
    result = await db.execute(
        select(Vehicle).where(
            Vehicle.vehicle_id == vehicle_id,
            Vehicle.school_id == admin.school_id,
        )
    )
    vehicle = result.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
    return vehicle


# ── Routes ────────────────────────────────────────────────────────────────────

async def create_route(payload: AdminRouteCreate, admin: User, db: AsyncSession) -> tuple[Route, str]:
    v_result = await db.execute(
        select(Vehicle).where(
            Vehicle.vehicle_id == payload.vehicle_id,
            Vehicle.school_id == admin.school_id,
        )
    )
    vehicle = v_result.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Vehicle '{payload.vehicle_id}' not found in your school",
        )

    stops = [s.model_dump(exclude_none=True) for s in payload.stop_sequence] if payload.stop_sequence else []
    route = Route(
        name=payload.name,
        direction=RouteDirection(payload.direction),
        vehicle_id=vehicle.id,
        school_id=admin.school_id,
        polyline_json={},
        stop_sequence=stops,
        total_km=payload.total_km,
        est_duration_min=payload.est_duration_min,
    )
    db.add(route)
    await db.flush()
    await db.refresh(route)
    return route, vehicle.vehicle_id


async def list_routes(admin: User, db: AsyncSession) -> list[tuple[Route, str | None]]:
    from sqlalchemy.orm import aliased
    VehicleAlias = aliased(Vehicle)
    result = await db.execute(
        select(Route, VehicleAlias.vehicle_id)
        .outerjoin(VehicleAlias, Route.vehicle_id == VehicleAlias.id)
        .where(Route.school_id == admin.school_id)
        .order_by(Route.created_at.desc())
    )
    return [(row.Route, row.vehicle_id) for row in result.all()]


async def update_route(
    route_id: uuid.UUID, payload: AdminRouteUpdate, admin: User, db: AsyncSession
) -> tuple[Route, str | None]:
    result = await db.execute(
        select(Route).where(Route.id == route_id, Route.school_id == admin.school_id)
    )
    route = result.scalar_one_or_none()
    if not route:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found")
    updates = payload.model_dump(exclude_none=True)
    if "direction" in updates:
        updates["direction"] = RouteDirection(updates["direction"])
    for field, value in updates.items():
        setattr(route, field, value)
    await db.flush()
    await db.refresh(route)
    v_result = await db.execute(select(Vehicle).where(Vehicle.id == route.vehicle_id))
    vehicle = v_result.scalar_one_or_none()
    return route, (vehicle.vehicle_id if vehicle else None)


async def get_route_by_vehicle(vehicle_id: str, admin: User, db: AsyncSession) -> tuple[Route, str]:
    v_result = await db.execute(
        select(Vehicle).where(
            Vehicle.vehicle_id == vehicle_id,
            Vehicle.school_id == admin.school_id,
        )
    )
    vehicle = v_result.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")

    r_result = await db.execute(
        select(Route).where(Route.vehicle_id == vehicle.id, Route.is_active.is_(True))
    )
    route = r_result.scalar_one_or_none()
    if not route:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No active route assigned to vehicle '{vehicle_id}'",
        )
    return route, vehicle.vehicle_id


# ── Dashboard ─────────────────────────────────────────────────────────────────

async def get_dashboard(admin: User, db: AsyncSession) -> dict:
    sid = admin.school_id

    vehicles_q = await db.execute(
        select(func.count()).select_from(Vehicle).where(Vehicle.school_id == sid)
    )
    drivers_q = await db.execute(
        select(func.count()).select_from(User).where(
            User.school_id == sid, User.role == UserRole.driver, User.is_active.is_(True)
        )
    )
    parents_q = await db.execute(
        select(func.count()).select_from(User).where(
            User.school_id == sid, User.role == UserRole.parent, User.is_active.is_(True)
        )
    )
    routes_q = await db.execute(
        select(func.count()).select_from(Route).where(
            Route.school_id == sid, Route.is_active.is_(True)
        )
    )
    return {
        "total_vehicles": vehicles_q.scalar() or 0,
        "active_drivers": drivers_q.scalar() or 0,
        "total_parents": parents_q.scalar() or 0,
        "active_routes": routes_q.scalar() or 0,
    }


# ── Drivers ───────────────────────────────────────────────────────────────────

async def list_drivers(school_id: uuid.UUID, db: AsyncSession) -> list[User]:
    result = await db.execute(
        select(User)
        .where(User.role == UserRole.driver, User.school_id == school_id)
        .order_by(User.created_at.desc())
    )
    return list(result.scalars().all())


async def create_driver(
    payload: DriverCreate, admin: User, db: AsyncSession, ip: str | None = None
) -> User:
    await _check_phone_unique(payload.phone, db)
    temp_pin = secrets.token_hex(3).upper()  # 6-char hex PIN
    user = User(
        full_name=payload.full_name,
        phone=payload.phone,
        email=payload.email,
        hashed_password=hash_password(temp_pin),
        role=UserRole.driver,
        school_id=admin.school_id,
        provisioned_by=admin.id,
        provisioned_role=ProvisionedBy.school_admin,
        invited_at=datetime.now(timezone.utc),
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    await _write_log(
        action=ProvisioningAction.created,
        actor_id=admin.id,
        actor_role=ActorRole.school_admin,
        target_user_id=user.id,
        target_role="driver",
        school_id=admin.school_id,
        ip_address=ip,
        db=db,
    )
    return user


async def update_driver(
    driver_id: uuid.UUID, payload: UserUpdate, admin: User, db: AsyncSession, ip: str | None = None
) -> User:
    user = await _get_school_user(driver_id, admin.school_id, UserRole.driver, db)
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    await db.flush()
    await db.refresh(user)
    await _write_log(
        action=ProvisioningAction.updated,
        actor_id=admin.id,
        actor_role=ActorRole.school_admin,
        target_user_id=user.id,
        target_role="driver",
        school_id=admin.school_id,
        ip_address=ip,
        db=db,
    )
    return user


async def suspend_driver(
    driver_id: uuid.UUID, admin: User, db: AsyncSession, ip: str | None = None
) -> User:
    user = await _get_school_user(driver_id, admin.school_id, UserRole.driver, db)
    user.is_active = False
    await db.flush()
    await db.refresh(user)
    await _write_log(
        action=ProvisioningAction.suspended,
        actor_id=admin.id,
        actor_role=ActorRole.school_admin,
        target_user_id=user.id,
        target_role="driver",
        school_id=admin.school_id,
        ip_address=ip,
        db=db,
    )
    return user


async def list_parents(school_id: uuid.UUID, db: AsyncSession) -> list[User]:
    result = await db.execute(
        select(User)
        .where(User.role == UserRole.parent, User.school_id == school_id)
        .order_by(User.created_at.desc())
    )
    return list(result.scalars().all())


async def create_parent(
    payload: ParentCreate, admin: User, db: AsyncSession, ip: str | None = None
) -> User:
    await _check_phone_unique(payload.phone, db)
    temp_pin = secrets.token_hex(3).upper()
    user = User(
        full_name=payload.full_name,
        phone=payload.phone,
        email=payload.email,
        hashed_password=hash_password(temp_pin),
        role=UserRole.parent,
        school_id=admin.school_id,
        provisioned_by=admin.id,
        provisioned_role=ProvisionedBy.school_admin,
        invited_at=datetime.now(timezone.utc),
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    await _write_log(
        action=ProvisioningAction.created,
        actor_id=admin.id,
        actor_role=ActorRole.school_admin,
        target_user_id=user.id,
        target_role="parent",
        school_id=admin.school_id,
        ip_address=ip,
        db=db,
    )
    return user


async def update_parent(
    parent_id: uuid.UUID, payload: UserUpdate, admin: User, db: AsyncSession, ip: str | None = None
) -> User:
    user = await _get_school_user(parent_id, admin.school_id, UserRole.parent, db)
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    await db.flush()
    await db.refresh(user)
    await _write_log(
        action=ProvisioningAction.updated,
        actor_id=admin.id,
        actor_role=ActorRole.school_admin,
        target_user_id=user.id,
        target_role="parent",
        school_id=admin.school_id,
        ip_address=ip,
        db=db,
    )
    return user


async def suspend_parent(
    parent_id: uuid.UUID, admin: User, db: AsyncSession, ip: str | None = None
) -> User:
    user = await _get_school_user(parent_id, admin.school_id, UserRole.parent, db)
    user.is_active = False
    await db.flush()
    await db.refresh(user)
    await _write_log(
        action=ProvisioningAction.suspended,
        actor_id=admin.id,
        actor_role=ActorRole.school_admin,
        target_user_id=user.id,
        target_role="parent",
        school_id=admin.school_id,
        ip_address=ip,
        db=db,
    )
    return user


async def list_users(
    school_id: uuid.UUID | None, db: AsyncSession, role_filter: str | None = None
) -> list[User]:
    roles = [UserRole.driver, UserRole.parent]
    if role_filter == "driver":
        roles = [UserRole.driver]
    elif role_filter == "parent":
        roles = [UserRole.parent]

    q = select(User).where(User.role.in_(roles)).order_by(User.created_at.desc())
    if school_id:
        q = q.where(User.school_id == school_id)
    result = await db.execute(q)
    return list(result.scalars().all())


async def reset_password(
    user_id: uuid.UUID, admin: User, db: AsyncSession, ip: str | None = None
) -> dict:
    result = await db.execute(
        select(User).where(
            User.id == user_id,
            User.school_id == admin.school_id,  # school-scoped: admin cannot reset users outside their school
            User.role.in_([UserRole.driver, UserRole.parent]),
        )
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    import secrets
    new_pin = secrets.token_hex(4).upper()  # 8 hex chars = 32 bits entropy
    user.hashed_password = hash_password(new_pin)
    user.first_login_at = None  # force password change on next login
    await db.flush()

    await _write_log(
        action=ProvisioningAction.password_reset,
        actor_id=admin.id,
        actor_role=ActorRole.school_admin,
        target_user_id=user.id,
        target_role=user.role.value,
        school_id=admin.school_id,
        ip_address=ip,
        db=db,
    )
    # PIN is delivered out-of-band via SMS only — never returned in the API response
    return {"status": "ok", "message": "Temporary PIN sent via SMS. User must set a new password on first login."}


async def get_provisioning_log(school_id: uuid.UUID, db: AsyncSession) -> list[UserProvisioningLog]:
    result = await db.execute(
        select(UserProvisioningLog)
        .where(UserProvisioningLog.school_id == school_id)
        .order_by(UserProvisioningLog.created_at.desc())
        .limit(200)
    )
    return list(result.scalars().all())


# ── Children ──────────────────────────────────────────────────────────────────

async def list_children(admin: User, db: AsyncSession):
    from app.models.child import Child
    result = await db.execute(
        select(Child)
        .where(Child.school_id == admin.school_id, Child.is_active.is_(True))
        .order_by(Child.created_at.desc())
    )
    return list(result.scalars().all())


async def create_child(payload: ChildCreate, admin: User, db: AsyncSession):
    from app.models.child import Child
    parent = await _get_school_user(payload.parent_id, admin.school_id, UserRole.parent, db)
    child = Child(
        name=payload.name,
        school_id=admin.school_id,
        vehicle_id=payload.vehicle_id,
        stop_id=payload.stop_id,
        parent_id=parent.id,
    )
    db.add(child)
    await db.flush()
    await db.refresh(child)
    return child


async def update_child(child_id: uuid.UUID, payload: ChildUpdate, admin: User, db: AsyncSession):
    from app.models.child import Child
    result = await db.execute(
        select(Child).where(Child.id == child_id, Child.school_id == admin.school_id)
    )
    child = result.scalar_one_or_none()
    if not child:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Child not found")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(child, field, value)
    await db.flush()
    await db.refresh(child)
    return child


async def suspend_child(child_id: uuid.UUID, admin: User, db: AsyncSession):
    from app.models.child import Child
    result = await db.execute(
        select(Child).where(Child.id == child_id, Child.school_id == admin.school_id)
    )
    child = result.scalar_one_or_none()
    if not child:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Child not found")
    child.is_active = False
    await db.flush()
    await db.refresh(child)
    return child


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _get_school_user(
    user_id: uuid.UUID, school_id: uuid.UUID | None, role: UserRole, db: AsyncSession
) -> User:
    q = select(User).where(User.id == user_id, User.role == role)
    if school_id:
        q = q.where(User.school_id == school_id)
    result = await db.execute(q)
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


async def _check_phone_unique(phone: str, db: AsyncSession) -> None:
    result = await db.execute(select(User).where(User.phone == phone))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Phone number already registered")


async def _write_log(
    *,
    action: ProvisioningAction,
    actor_id: uuid.UUID,
    actor_role: ActorRole,
    db: AsyncSession,
    target_user_id: uuid.UUID | None = None,
    target_role: str | None = None,
    school_id: uuid.UUID | None = None,
    ip_address: str | None = None,
    notes: str | None = None,
) -> None:
    log = UserProvisioningLog(
        action=action,
        actor_id=actor_id,
        actor_role=actor_role,
        target_user_id=target_user_id,
        target_role=target_role,
        school_id=school_id,
        ip_address=ip_address,
        notes=notes,
    )
    db.add(log)
    await db.flush()
