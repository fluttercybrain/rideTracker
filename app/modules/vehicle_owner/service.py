import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User, UserRole
from app.models.vehicle import Vehicle


async def list_owned_vehicles(owner: User, db: AsyncSession) -> list[Vehicle]:
    result = await db.execute(
        select(Vehicle)
        .where(Vehicle.school_id == owner.school_id, Vehicle.driver_id == owner.id)
        .order_by(Vehicle.created_at.desc())
    )
    return list(result.scalars().all())
