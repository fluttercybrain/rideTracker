from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import require_role
from app.models.user import User, UserRole
from app.modules.route.service import create_route, get_route_by_vehicle
from app.schemas.route import RouteCreate, RouteResponse

router = APIRouter(prefix="/route", tags=["Routes"])


@router.post(
    "",
    response_model=RouteResponse,
    status_code=201,
    summary="Create a route and assign it to a vehicle (admin only)",
    responses={
        201: {
            "description": "Route created",
            "content": {
                "application/json": {
                    "example": {
                        "id": "660e8400-e29b-41d4-a716-446655440002",
                        "name": "Route A - Morning",
                        "description": "Picks up students from Sector 17",
                        "waypoints": [
                            {"latitude": 30.71, "longitude": 76.70, "name": "Sector 17", "order": 1},
                            {"latitude": 30.72, "longitude": 76.71, "name": "Sector 22", "order": 2},
                        ],
                        "is_active": True,
                        "vehicle_id": "550e8400-e29b-41d4-a716-446655440001",
                        "created_at": "2026-04-14T09:00:00Z",
                    }
                }
            },
        },
    },
)
async def create(
    payload: RouteCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role(UserRole.school_admin)),
):
    return await create_route(payload, db)


@router.get(
    "/{vehicle_id}",
    response_model=RouteResponse,
    summary="Get the active route for a vehicle",
)
async def get(
    vehicle_id: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role(UserRole.school_admin, UserRole.driver, UserRole.parent)),
):
    return await get_route_by_vehicle(vehicle_id, db)
