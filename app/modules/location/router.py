from fastapi import APIRouter, BackgroundTasks, Depends

from app.dependencies import require_role
from app.models.user import User, UserRole
from app.modules.location.service import get_latest_location, process_location
from app.schemas.location import LatestLocationResponse, LocationAcceptedResponse, LocationPayload

router = APIRouter(prefix="/location", tags=["Location"])


@router.post(
    "",
    response_model=LocationAcceptedResponse,
    summary="Ingest a GPS fix from the driver app",
    responses={
        200: {
            "description": "Fix accepted and published",
            "content": {
                "application/json": {
                    "example": {
                        "status": "ok",
                        "vehicleId": "bus_001",
                        "published": True,
                    }
                }
            },
        },
        422: {"description": "GPS accuracy too poor or payload invalid"},
    },
)
async def ingest_location(
    payload: LocationPayload,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(require_role(UserRole.driver)),
):
    return await process_location(payload, background_tasks)


@router.get(
    "/{vehicle_id}",
    response_model=LatestLocationResponse,
    summary="REST fallback — get latest cached position for a vehicle",
    responses={
        200: {
            "description": "Latest known position",
            "content": {
                "application/json": {
                    "example": {
                        "vehicleId": "bus_001",
                        "latitude": 30.708838,
                        "longitude": 76.7027946,
                        "accuracy": 8.5,
                        "speed": 12.3,
                        "heading": 90.0,
                        "timestamp": "2026-04-14T09:15:30+00:00",
                        "source": "cache",
                    }
                }
            },
        },
        404: {"description": "No cached location for this vehicle"},
    },
)
async def fetch_location(
    vehicle_id: str,
    _: User = Depends(require_role(UserRole.school_admin, UserRole.driver, UserRole.parent)),
):
    return await get_latest_location(vehicle_id)
