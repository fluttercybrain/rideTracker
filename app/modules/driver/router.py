import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.redis_client import get_redis
from app.dependencies import require_role
from app.models.trip import Trip, TripStatus
from app.models.user import User, UserRole
from app.models.vehicle import Vehicle
from app.modules.auth.service import login
from app.modules.driver.service import end_shift, get_assignment, start_shift
from app.schemas.auth import LoginRequest, TokenResponse
from app.schemas.driver import (
    DriverAssignmentResponse,
    ShiftEndRequest,
    ShiftEndResponse,
    ShiftStartResponse,
)

router = APIRouter(prefix="/api/driver", tags=["Driver"])

_driver = require_role(UserRole.driver)


@router.post("/auth/login", response_model=TokenResponse)
async def driver_login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    return await login(payload, db)


@router.get(
    "/me/assignment",
    response_model=DriverAssignmentResponse,
    summary="Get the current driver's vehicle and route assignment",
)
async def get_my_assignment(
    driver: User = Depends(_driver),
    db: AsyncSession = Depends(get_db),
):
    return await get_assignment(driver, db)


@router.post(
    "/shift/start",
    response_model=ShiftStartResponse,
    summary="Start a driving shift — records vehicle and timestamp in Redis",
)
async def start_my_shift(
    driver: User = Depends(_driver),
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
):
    assignment = await get_assignment(driver, db)
    vehicle_id = assignment.vehicle_id or "unassigned"

    # Create a Trip DB record so boarding events have a trip to reference
    if assignment.has_assignment and assignment.vehicle_id and assignment.route_id:
        v_result = await db.execute(select(Vehicle).where(Vehicle.vehicle_id == assignment.vehicle_id))
        vehicle = v_result.scalar_one_or_none()
        if vehicle:
            trip = Trip(
                vehicle_id=vehicle.id,
                route_id=uuid.UUID(assignment.route_id),
                driver_id=driver.id,
                start_time=datetime.now(timezone.utc),
                status=TripStatus.active,
            )
            db.add(trip)
            await db.flush()

    return await start_shift(driver, vehicle_id, redis)


@router.post(
    "/shift/end",
    response_model=ShiftEndResponse,
    summary="End the active driving shift",
)
async def end_my_shift(
    payload: ShiftEndRequest,
    driver: User = Depends(_driver),
    redis=Depends(get_redis),
):
    return await end_shift(driver, payload.fix_count, redis)


@router.get("/shift/today", response_model=DriverAssignmentResponse)
async def get_today_shift(
    driver: User = Depends(_driver),
    db: AsyncSession = Depends(get_db),
):
    return await get_assignment(driver, db)


@router.post("/boarding/{stop_id}/{child_id}")
async def boarding_action(
    stop_id: str,
    child_id: str,
    body: dict,
    driver: User = Depends(_driver),
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
):
    from sqlalchemy import select
    from app.models.child import Child
    from app.models.vehicle import Vehicle

    action = body.get("action", "on").lower()
    if action not in ("on", "absent"):
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="action must be 'on' or 'absent'")

    vehicle = await db.execute(select(Vehicle).where(Vehicle.driver_id == driver.id))
    vehicle = vehicle.scalar_one_or_none()
    if not vehicle:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="No vehicle assigned to this driver")

    import uuid as _uuid
    try:
        child_uuid = _uuid.UUID(child_id)
    except ValueError:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Invalid child_id format")

    child = await db.execute(
        select(Child).where(Child.id == child_uuid, Child.vehicle_id == vehicle.id, Child.is_active.is_(True))
    )
    child = child.scalar_one_or_none()
    if not child:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Child not found on this vehicle")

    boarding_key = f"boarding:{driver.id}:{stop_id}:{child_id}"
    await redis.set(boarding_key, action, ex=86400)

    return {"status": "ok", "action": action, "child_id": child_id, "stop_id": stop_id}


@router.post("/emergency")
async def trigger_emergency(
    driver: User = Depends(_driver),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import select
    from app.models.vehicle import Vehicle
    from app.modules.notifications import service as notif
    v_result = await db.execute(select(Vehicle).where(Vehicle.driver_id == driver.id))
    vehicle = v_result.scalar_one_or_none()
    vehicle_id = getattr(vehicle, "vehicle_id", None) or "unassigned"
    await notif.notify_incident(vehicle_id, driver.full_name, db)
    return {"status": "ok", "alert": "incident triggered"}


@router.get("/messages")
async def get_driver_messages(driver: User = Depends(_driver)):
    return {"messages": []}
