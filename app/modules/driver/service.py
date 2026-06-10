import json
from datetime import datetime, timezone

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assignment import Assignment
from app.models.route import Route
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.driver import (
    DriverAssignmentResponse,
    ShiftEndResponse,
    ShiftStartResponse,
)

_SHIFT_PREFIX = "shift:"


async def get_assignment(driver: User, db: AsyncSession) -> DriverAssignmentResponse:
    result = await db.execute(
        select(Assignment, Vehicle, Route)
        .join(Vehicle, Assignment.vehicle_id == Vehicle.id)
        .outerjoin(Route, Assignment.route_id == Route.id)
        .where(
            and_(
                Assignment.user_id == driver.id,
                Assignment.is_active.is_(True),
            )
        )
        .limit(1)
    )
    row = result.first()
    if not row:
        return DriverAssignmentResponse(has_assignment=False)

    assignment, vehicle, route = row
    stops = route.stop_sequence if route and route.stop_sequence else []
    stop_count = len(stops)

    # Load active children on this vehicle
    from app.models.child import Child
    from app.schemas.driver import DriverChild
    child_result = await db.execute(
        select(Child).where(Child.vehicle_id == vehicle.id, Child.is_active.is_(True))
    )
    children_list = list(child_result.scalars().all())
    passenger_count = len(children_list)
    children = [
        DriverChild(id=str(c.id), name=c.name, stop_id=c.stop_id or "")
        for c in children_list
    ]

    return DriverAssignmentResponse(
        has_assignment=True,
        vehicle_id=vehicle.vehicle_id,
        vehicle_display_id=vehicle.vehicle_id,
        route_name=route.name if route else None,
        route_id=str(assignment.route_id) if assignment.route_id else None,
        stop_count=stop_count,
        passenger_count=passenger_count,
        stops=stops,
        children=children,
    )


async def start_shift(driver: User, vehicle_id: str, redis) -> ShiftStartResponse:
    now = datetime.now(timezone.utc)
    payload = {
        "user_id": str(driver.id),
        "vehicle_id": vehicle_id,
        "started_at": now.isoformat(),
    }
    key = f"{_SHIFT_PREFIX}{driver.id}"
    await redis.set(key, json.dumps(payload), ex=86400)
    return ShiftStartResponse(vehicle_id=vehicle_id, started_at=now.isoformat())


async def end_shift(driver: User, fix_count: int, redis) -> ShiftEndResponse:
    key = f"{_SHIFT_PREFIX}{driver.id}"
    raw = await redis.get(key)
    now = datetime.now(timezone.utc)

    vehicle_id = "unknown"
    started_at = now.isoformat()
    duration = 0

    if raw:
        data = json.loads(raw)
        vehicle_id = data.get("vehicle_id", "unknown")
        started_at = data["started_at"]
        start_dt = datetime.fromisoformat(started_at)
        duration = max(0, int((now - start_dt).total_seconds() / 60))
        await redis.delete(key)

    return ShiftEndResponse(
        vehicle_id=vehicle_id,
        started_at=started_at,
        ended_at=now.isoformat(),
        duration_minutes=duration,
        fix_count=fix_count,
    )
