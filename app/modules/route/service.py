from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.route import Route
from app.models.vehicle import Vehicle
from app.schemas.route import RouteCreate, RouteResponse


async def create_route(payload: RouteCreate, db: AsyncSession) -> RouteResponse:
    vehicle_uuid = None
    if payload.vehicle_id:
        result = await db.execute(
            select(Vehicle).where(Vehicle.vehicle_id == payload.vehicle_id)
        )
        vehicle = result.scalar_one_or_none()
        if not vehicle:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Vehicle '{payload.vehicle_id}' not found",
            )
        vehicle_uuid = vehicle.id

    route = Route(
        name=payload.name,
        description=payload.description,
        waypoints=[w.model_dump() for w in payload.waypoints] if payload.waypoints else None,
        vehicle_id=vehicle_uuid,
    )
    db.add(route)
    await db.flush()
    await db.refresh(route)
    return _to_schema(route)


async def get_route_by_vehicle(vehicle_id: str, db: AsyncSession) -> RouteResponse:
    result = await db.execute(select(Vehicle).where(Vehicle.vehicle_id == vehicle_id))
    vehicle = result.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")

    result = await db.execute(
        select(Route).where(Route.vehicle_id == vehicle.id, Route.is_active.is_(True))
    )
    route = result.scalar_one_or_none()
    if not route:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No active route assigned to vehicle '{vehicle_id}'",
        )
    return _to_schema(route)


def _to_schema(r: Route) -> RouteResponse:
    return RouteResponse(
        id=str(r.id),
        name=r.name,
        description=r.description,
        waypoints=r.waypoints,
        is_active=r.is_active,
        vehicle_id=str(r.vehicle_id) if r.vehicle_id else None,
        created_at=r.created_at,
    )
