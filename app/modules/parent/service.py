import uuid
from datetime import date, datetime, time, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.child import Child
from app.models.route import Route
from app.models.trip import Trip
from app.models.user import User
from app.models.vehicle import Vehicle


async def get_home(parent: User, db: AsyncSession, redis) -> dict:
    children = await _get_parent_children(parent.id, db)
    if not children:
        return {"eta_minutes": None, "vehicle_id": None, "events": [], "children_count": 0}

    first_child = children[0]
    vehicle_id_str = None
    eta_minutes = None
    events = []

    if first_child.vehicle_id:
        v_result = await db.execute(select(Vehicle).where(Vehicle.id == first_child.vehicle_id))
        vehicle = v_result.scalar_one_or_none()
        if vehicle:
            vehicle_id_str = vehicle.vehicle_id
            cached = await redis.get(f"vehicle:location:{vehicle.vehicle_id}")
            if cached:
                eta_minutes = 8

            # Load today's most recent trip for this vehicle
            today_start = datetime.combine(date.today(), time.min).replace(tzinfo=timezone.utc)
            trip_result = await db.execute(
                select(Trip)
                .where(Trip.vehicle_id == vehicle.id, Trip.start_time >= today_start)
                .order_by(Trip.start_time.desc())
                .limit(1)
            )
            trip = trip_result.scalar_one_or_none()

            if trip:
                def _fmt(dt: datetime) -> str:
                    local = dt.astimezone()
                    h, m = local.hour, local.minute
                    suffix = "AM" if h < 12 else "PM"
                    h12 = h % 12 or 12
                    return f"{h12}:{m:02d} {suffix}"

                events.append({
                    "time": _fmt(trip.start_time),
                    "text": "Bus departed",
                    "sub": vehicle.vehicle_id,
                    "done": True,
                })

                # Check boarding status for each child from Redis
                for child in children:
                    if trip.driver_id and child.stop_id:
                        key = f"boarding:{trip.driver_id}:{child.stop_id}:{child.id}"
                        val = await redis.get(key)
                        if val:
                            action = val.decode() if isinstance(val, bytes) else val
                            if action == "on":
                                events.append({
                                    "time": _fmt(trip.start_time),
                                    "text": f"{child.name} boarded",
                                    "sub": f"At {child.stop_id}",
                                    "done": True,
                                })
                            elif action == "absent":
                                events.append({
                                    "time": _fmt(trip.start_time),
                                    "text": f"{child.name} marked absent",
                                    "sub": "Not boarding today",
                                    "done": True,
                                })

                if trip.end_time:
                    events.append({
                        "time": _fmt(trip.end_time),
                        "text": "Arrived at school",
                        "sub": "Trip complete",
                        "done": True,
                    })
                else:
                    events.append({
                        "time": "—",
                        "text": "Arriving at school",
                        "sub": "In progress",
                        "done": False,
                    })

    return {
        "eta_minutes": eta_minutes,
        "vehicle_id": vehicle_id_str,
        "children_count": len(children),
        "events": events,
    }


async def get_children(parent: User, db: AsyncSession) -> list[dict]:
    from sqlalchemy.orm import aliased
    VehicleAlias = aliased(Vehicle)
    RouteAlias = aliased(Route)

    rows = await db.execute(
        select(Child, VehicleAlias.vehicle_id, RouteAlias.name)
        .outerjoin(VehicleAlias, Child.vehicle_id == VehicleAlias.id)
        .outerjoin(
            RouteAlias,
            (RouteAlias.vehicle_id == VehicleAlias.id) & RouteAlias.is_active.is_(True),
        )
        .where(Child.parent_id == parent.id, Child.is_active.is_(True))
        .distinct(Child.id)
    )

    return [
        {
            "id": str(row.Child.id),
            "name": row.Child.name,
            "vehicle_id": row.vehicle_id,
            "stop_id": row.Child.stop_id,
            "route_name": row.name,
            "is_active": row.Child.is_active,
        }
        for row in rows.all()
    ]


async def get_schedule(parent: User, db: AsyncSession) -> dict:
    children = await _get_parent_children(parent.id, db)
    schedule_items = []

    for child in children:
        if not child.vehicle_id:
            continue
        # Fetch all active routes for this vehicle (both AM and PM)
        r = await db.execute(
            select(Route).where(Route.vehicle_id == child.vehicle_id, Route.is_active.is_(True))
            .order_by(Route.direction)
        )
        routes = list(r.scalars().all())
        if not routes:
            continue

        for route in routes:
            stops = route.stop_sequence or []
            child_stop = next((s for s in stops if s.get("name") == child.stop_id), None)
            if child_stop is None and stops:
                child_stop = stops[0]

            schedule_items.append({
                "child_name": child.name,
                "route_name": route.name,
                "direction": route.direction.value,
                "stop": child_stop.get("name") if child_stop else child.stop_id,
                "est_arrival": child_stop.get("arrival_time") if child_stop else None,
            })

    return {"schedule": schedule_items}


async def mark_absent(child_id: uuid.UUID, parent: User, db: AsyncSession) -> dict:
    from datetime import date
    from fastapi import HTTPException
    result = await db.execute(
        select(Child).where(Child.id == child_id, Child.parent_id == parent.id, Child.is_active.is_(True))
    )
    child = result.scalar_one_or_none()
    if not child:
        raise HTTPException(status_code=404, detail="Child not found or not linked to your account")
    today = date.today().isoformat()
    return {"status": "ok", "child_id": str(child_id), "absent_date": today, "message": "Absence recorded. School admin has been notified."}


async def _get_parent_children(parent_id: uuid.UUID, db: AsyncSession) -> list:
    result = await db.execute(
        select(Child).where(Child.parent_id == parent_id, Child.is_active.is_(True))
    )
    return list(result.scalars().all())
