from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import require_role
from app.models.user import User, UserRole
from app.modules.vehicle.service import create_vehicle, get_vehicle
from app.schemas.vehicle import VehicleCreate, VehicleResponse

router = APIRouter(prefix="/vehicle", tags=["Vehicles"])


@router.post(
    "",
    response_model=VehicleResponse,
    status_code=201,
    summary="Register a new vehicle (admin only)",
    responses={
        201: {
            "description": "Vehicle registered",
            "content": {
                "application/json": {
                    "example": {
                        "id": "550e8400-e29b-41d4-a716-446655440001",
                        "vehicle_id": "bus_001",
                        "license_plate": "PB-10-AB-1234",
                        "vehicle_type": "bus",
                        "capacity": 40,
                        "status": "offline",
                        "is_active": True,
                        "created_at": "2026-04-14T09:00:00Z",
                    }
                }
            },
        },
        409: {"description": "vehicle_id already exists"},
    },
)
async def create(
    payload: VehicleCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role(UserRole.school_admin)),
):
    return await create_vehicle(payload, db)


@router.get(
    "/{vehicle_id}",
    response_model=VehicleResponse,
    summary="Get vehicle details",
)
async def get(
    vehicle_id: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role(UserRole.school_admin, UserRole.driver, UserRole.parent)),
):
    return await get_vehicle(vehicle_id, db)
