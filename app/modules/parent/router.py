import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.redis_client import get_redis
from app.dependencies import require_role
from app.models.user import User, UserRole
from app.modules.auth.service import login
from app.modules.parent import service
from app.schemas.auth import LoginRequest, TokenResponse

router = APIRouter(prefix="/api/parent", tags=["Parent"])

_parent = require_role(UserRole.parent)


@router.post("/auth/login", response_model=TokenResponse)
async def parent_login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    return await login(payload, db)


@router.get("/home")
async def parent_home(
    parent: User = Depends(_parent),
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
):
    return await service.get_home(parent, db, redis)


@router.get("/children")
async def get_children(
    parent: User = Depends(_parent),
    db: AsyncSession = Depends(get_db),
):
    return {"children": await service.get_children(parent, db)}


@router.get("/schedule")
async def get_schedule(
    parent: User = Depends(_parent),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_schedule(parent, db)


@router.post("/absent/{child_id}")
async def mark_absent(
    child_id: uuid.UUID,
    parent: User = Depends(_parent),
    db: AsyncSession = Depends(get_db),
):
    return await service.mark_absent(child_id, parent, db)


@router.post("/pickup-change")
async def request_pickup_change(body: dict, parent: User = Depends(_parent)):
    return {"status": "pending_approval"}


@router.get("/messages")
async def get_messages(parent: User = Depends(_parent)):
    return {"messages": []}


@router.get("/live/{vehicle_id}")
async def get_live_location(
    vehicle_id: str,
    parent: User = Depends(_parent),
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
):
    import json
    from fastapi import HTTPException
    from sqlalchemy import select
    from app.models.child import Child
    from app.models.vehicle import Vehicle

    # Ownership check: parent must have a child assigned to this vehicle
    v_result = await db.execute(select(Vehicle).where(Vehicle.vehicle_id == vehicle_id))
    vehicle = v_result.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=404, detail=f"Vehicle '{vehicle_id}' not found")

    child_result = await db.execute(
        select(Child).where(
            Child.parent_id == parent.id,
            Child.vehicle_id == vehicle.id,
            Child.is_active.is_(True),
        ).limit(1)
    )
    if not child_result.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="You do not have a child on this vehicle")

    raw = await redis.get(f"vehicle:location:{vehicle_id}")
    if not raw:
        raise HTTPException(status_code=404, detail=f"No live data for vehicle '{vehicle_id}'")
    data = json.loads(raw)
    return {**data, "source": "cache"}
