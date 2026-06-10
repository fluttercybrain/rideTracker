from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import require_role
from app.models.user import User, UserRole
from app.modules.auth.service import login
from app.modules.vehicle_owner import service
from app.schemas.admin import AdminVehicleResponse
from app.schemas.auth import LoginRequest, TokenResponse

router = APIRouter(prefix="/api/vehicle-owner", tags=["Vehicle Owner"])

_vehicle_owner = require_role(UserRole.vehicle_owner)


@router.post("/auth/login", response_model=TokenResponse)
async def vehicle_owner_login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    return await login(payload, db)


@router.get("/vehicles", response_model=list[AdminVehicleResponse])
async def list_my_vehicles(
    owner: User = Depends(_vehicle_owner),
    db: AsyncSession = Depends(get_db),
):
    vehicles = await service.list_owned_vehicles(owner, db)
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
