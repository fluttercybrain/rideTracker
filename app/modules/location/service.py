"""
Location processing pipeline
─────────────────────────────
1.  Validate GPS accuracy (reject > MAX_ACCURACY_METERS).
2.  Compare with the previous cached fix:
      • skip  if moved < MIN_MOVEMENT_METERS AND elapsed < FORCE_UPDATE_SECONDS
      • accept otherwise
3.  Write latest fix to Redis (key = vehicle:location:{vehicleId}, TTL 1 h).
4.  Publish to Redis pub/sub (channel = vehicle_updates:{vehicleId}).
5.  Persist to PostgreSQL via a FastAPI BackgroundTask (non-blocking).

The WebSocket manager is subscribed to step 4 and forwards to connected clients.
"""
import json
import logging
import math
from datetime import datetime, timezone

import redis.asyncio as aioredis
from fastapi import BackgroundTasks, HTTPException, status

from app.config import settings
from app.core.database import AsyncSessionLocal
from app.core.redis_client import get_redis
from app.models.location import Location
from app.schemas.location import LatestLocationResponse, LocationAcceptedResponse, LocationPayload

logger = logging.getLogger(__name__)

_LOCATION_KEY = "vehicle:location:{vehicle_id}"
_LOCATION_CHANNEL = "vehicle_updates:{vehicle_id}"


# ---------------------------------------------------------------------------
# Haversine distance (metres)
# ---------------------------------------------------------------------------

def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6_371_000  # Earth mean radius in metres
    φ1, φ2 = math.radians(lat1), math.radians(lat2)
    Δφ = math.radians(lat2 - lat1)
    Δλ = math.radians(lon2 - lon1)
    a = math.sin(Δφ / 2) ** 2 + math.cos(φ1) * math.cos(φ2) * math.sin(Δλ / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


# ---------------------------------------------------------------------------
# Main processing entry-point (called from the REST handler)
# ---------------------------------------------------------------------------

async def process_location(
    payload: LocationPayload,
    background_tasks: BackgroundTasks,
) -> LocationAcceptedResponse:
    # ── Step 1: accuracy gate ────────────────────────────────────────────
    if payload.accuracy > settings.MAX_ACCURACY_METERS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"GPS accuracy {payload.accuracy:.1f} m exceeds the "
                f"{settings.MAX_ACCURACY_METERS:.0f} m threshold — "
                "fix rejected (possibly mocked or indoors)."
            ),
        )

    redis: aioredis.Redis = await get_redis()
    cache_key = _LOCATION_KEY.format(vehicle_id=payload.vehicleId)
    channel = _LOCATION_CHANNEL.format(vehicle_id=payload.vehicleId)

    # ── Step 2: movement / time filter ──────────────────────────────────
    prev_raw = await redis.get(cache_key)
    if prev_raw:
        prev = json.loads(prev_raw)
        distance = _haversine_meters(
            prev["latitude"], prev["longitude"],
            payload.latitude, payload.longitude,
        )
        prev_ts = datetime.fromisoformat(prev["timestamp"])
        elapsed = (payload.timestamp.replace(tzinfo=timezone.utc) - prev_ts.replace(tzinfo=timezone.utc)).total_seconds()

        if distance < settings.MIN_MOVEMENT_METERS and elapsed < settings.FORCE_UPDATE_SECONDS:
            logger.debug(
                "[Location] %s skipped — moved %.1f m in %.1f s",
                payload.vehicleId, distance, elapsed,
            )
            return LocationAcceptedResponse(
                status="skipped",
                vehicleId=payload.vehicleId,
                reason=f"moved {distance:.1f} m in {elapsed:.1f} s (below thresholds)",
            )

    # ── Step 3: build canonical payload ─────────────────────────────────
    location_data = {
        "vehicleId": payload.vehicleId,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "accuracy": payload.accuracy,
        "speed": payload.speed,
        "heading": payload.heading,
        "timestamp": payload.timestamp.isoformat(),
    }

    # ── Step 4: cache in Redis ───────────────────────────────────────────
    await redis.set(cache_key, json.dumps(location_data), ex=3600)

    # ── Step 5: publish for WebSocket relay ─────────────────────────────
    await redis.publish(channel, json.dumps(location_data))
    logger.info("[Location] Published %s to %s", payload.vehicleId, channel)

    # ── Step 6: async DB write ───────────────────────────────────────────
    background_tasks.add_task(_persist_to_db, payload)

    return LocationAcceptedResponse(
        status="ok",
        vehicleId=payload.vehicleId,
        published=True,
    )


# ---------------------------------------------------------------------------
# Background DB persistence — runs after response is sent
# ---------------------------------------------------------------------------

async def _persist_to_db(payload: LocationPayload) -> None:
    """Write the GPS fix to PostgreSQL in a fresh session (fire-and-forget)."""
    async with AsyncSessionLocal() as session:
        try:
            session.add(
                Location(
                    vehicle_id=payload.vehicleId,
                    latitude=payload.latitude,
                    longitude=payload.longitude,
                    accuracy=payload.accuracy,
                    speed=payload.speed,
                    heading=payload.heading,
                    timestamp=payload.timestamp,
                )
            )
            await session.commit()
        except Exception as exc:
            await session.rollback()
            logger.error("[Location] DB persist failed for %s: %s", payload.vehicleId, exc)


# ---------------------------------------------------------------------------
# REST fallback: latest position from Redis cache
# ---------------------------------------------------------------------------

async def get_latest_location(vehicle_id: str) -> LatestLocationResponse:
    redis: aioredis.Redis = await get_redis()
    raw = await redis.get(_LOCATION_KEY.format(vehicle_id=vehicle_id))
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No cached location for vehicle '{vehicle_id}'",
        )
    data = json.loads(raw)
    return LatestLocationResponse(
        vehicleId=data["vehicleId"],
        latitude=data["latitude"],
        longitude=data["longitude"],
        accuracy=data.get("accuracy"),
        speed=data.get("speed"),
        heading=data.get("heading"),
        timestamp=data["timestamp"],
        source="cache",
    )
