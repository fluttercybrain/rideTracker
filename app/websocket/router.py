"""
WebSocket endpoints:
  ws://<host>/ws/{vehicleId}?token=<JWT>               — viewer legacy path (kept for compat)
  ws://<host>/api/parent/live/{vehicleId}?token=<JWT>  — viewer spec-correct path
  ws://<host>/api/driver/gps?token=<JWT>               — driver GPS publisher
"""
import json
import logging

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status

from app.core.redis_client import get_redis
from app.core.security import decode_token
from app.core.websocket_manager import ws_manager
from app.modules.notifications import service as notif

logger = logging.getLogger(__name__)
router = APIRouter(tags=["WebSocket"])


_VIEWER_ROLES = {"parent", "school_admin", "super_admin", "vehicle_owner"}


async def _require_viewer_token(websocket: WebSocket, token: str | None) -> bool:
    """Return True if token is valid and carries a viewer role; close and return False otherwise."""
    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return False
    try:
        payload = decode_token(token)
    except Exception:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return False
    if payload.get("role") not in _VIEWER_ROLES:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return False
    return True


async def _viewer_loop(websocket: WebSocket, vehicle_id: str) -> None:
    try:
        redis = await get_redis()
        cached = await redis.get(f"vehicle:location:{vehicle_id}")
        if cached:
            await websocket.send_text(cached)
    except Exception as exc:
        logger.warning("[WS] Could not send cached location for %s: %s", vehicle_id, exc)

    try:
        while True:
            text = await websocket.receive_text()
            if text.strip() == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        logger.info("[WS] Client disconnected from vehicle %s", vehicle_id)
    except Exception as exc:
        logger.error("[WS] Unexpected error for vehicle %s: %s", vehicle_id, exc)
    finally:
        await ws_manager.disconnect(websocket, vehicle_id)


@router.websocket("/ws/{vehicle_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    vehicle_id: str,
    token: str | None = Query(default=None, description="JWT access token for auth"),
):
    if not await _require_viewer_token(websocket, token):
        return
    await ws_manager.connect(websocket, vehicle_id)
    await _viewer_loop(websocket, vehicle_id)


@router.websocket("/api/parent/live/{vehicle_id}")
async def parent_live_endpoint(
    websocket: WebSocket,
    vehicle_id: str,
    token: str | None = Query(default=None, description="JWT access token for auth"),
):
    if not await _require_viewer_token(websocket, token):
        return
    await ws_manager.connect(websocket, vehicle_id)
    await _viewer_loop(websocket, vehicle_id)


@router.websocket("/api/driver/gps")
async def driver_gps_endpoint(
    websocket: WebSocket,
    token: str | None = Query(default=None, description="JWT access token for driver auth"),
):
    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    try:
        payload = decode_token(token)
    except Exception:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    if payload.get("role") != "driver":
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    driver_id = payload.get("sub")

    await websocket.accept()
    logger.info("[GPS-WS] Driver %s connected", driver_id)

    try:
        redis = await get_redis()
        while True:
            text = await websocket.receive_text()
            try:
                fix = json.loads(text)
            except json.JSONDecodeError:
                continue

            vehicle_id_bytes = await redis.get(f"driver:shift:{driver_id}")
            if not vehicle_id_bytes:
                continue

            vehicle_id = vehicle_id_bytes if isinstance(vehicle_id_bytes, str) else vehicle_id_bytes.decode()

            position_data = json.dumps(fix)
            await redis.set(f"vehicle:{vehicle_id}:latest_position", position_data, ex=60)
            await redis.publish(f"vehicle:{vehicle_id}", position_data)

            lat = fix.get("latitude") or fix.get("lat")
            lng = fix.get("longitude") or fix.get("lng")
            if lat is not None and lng is not None:
                from app.core.database import AsyncSessionLocal
                async with AsyncSessionLocal() as db:
                    await notif.notify_proximity(vehicle_id, float(lat), float(lng), db, redis)
                    await notif.check_route_deviation(vehicle_id, float(lat), float(lng), db, redis)

    except WebSocketDisconnect:
        logger.info("[GPS-WS] Driver %s disconnected", driver_id)
    except Exception as exc:
        logger.error("[GPS-WS] Error for driver %s: %s", driver_id, exc)
        try:
            await websocket.close()
        except Exception:
            pass
