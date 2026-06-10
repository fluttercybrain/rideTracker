from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.vehicle import Vehicle
from app.schemas.vehicle import VehicleCreate, VehicleResponse


async def create_vehicle(payload: VehicleCreate, db: AsyncSession) -> VehicleResponse:
    # Prevent duplicate vehicle_id
    existing = await db.execute(select(Vehicle).where(Vehicle.vehicle_id == payload.vehicle_id))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Vehicle '{payload.vehicle_id}' already exists",
        )

    vehicle = Vehicle(
        vehicle_id=payload.vehicle_id,
        license_plate=payload.license_plate,
        vehicle_type=payload.vehicle_type,
        capacity=payload.capacity,
    )
    db.add(vehicle)
    await db.flush()
    await db.refresh(vehicle)
    return _to_schema(vehicle)


async def get_vehicle(vehicle_id: str, db: AsyncSession) -> VehicleResponse:
    result = await db.execute(select(Vehicle).where(Vehicle.vehicle_id == vehicle_id))
    vehicle = result.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
    return _to_schema(vehicle)


def _to_schema(v: Vehicle) -> VehicleResponse:
    return VehicleResponse(
        id=str(v.id),
        vehicle_id=v.vehicle_id,
        license_plate=v.license_plate,
        vehicle_type=v.vehicle_type.value,
        capacity=v.capacity,
        status=v.status.value,
        is_active=v.is_active,
        created_at=v.created_at,
    )
