"""
Notification service — 4-level ladder as per FR-NOTIF-01 through FR-NOTIF-06.

Integration points:
  - notify_proximity() and check_route_deviation() are called from the driver GPS
    WebSocket handler (app/websocket/router.py) after each Redis write.
  - notify_signal_lost() is called when no GPS fix is received for > 30s (FR-GPS-04).

FCM setup:
  - Set FIREBASE_CREDENTIALS_JSON env var to the path of your service account JSON.
  - If not set, FCM calls are skipped gracefully (local dev mode).
"""
import json
import logging
import math
import os
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# FCM initialisation (lazy, skipped if credentials are absent)
# ---------------------------------------------------------------------------

_fcm_app = None


def _get_fcm_app():
    global _fcm_app
    if _fcm_app is not None:
        return _fcm_app
    cred_path = os.getenv("FIREBASE_CREDENTIALS_JSON")
    if not cred_path:
        return None
    try:
        import firebase_admin
        from firebase_admin import credentials
        cred = credentials.Certificate(cred_path)
        _fcm_app = firebase_admin.initialize_app(cred)
    except Exception as exc:
        logger.warning("[FCM] Failed to initialise Firebase: %s", exc)
    return _fcm_app


async def send_fcm(token: str, title: str, body: str, data: Optional[dict] = None) -> bool:
    """Send a single FCM push notification. Returns True on success."""
    app = _get_fcm_app()
    if app is None:
        logger.debug("[FCM] No credentials — skipping push: %s / %s", title, body)
        return False
    try:
        from firebase_admin import messaging
        message = messaging.Message(
            notification=messaging.Notification(title=title, body=body),
            data={k: str(v) for k, v in (data or {}).items()},
            token=token,
        )
        messaging.send(message)
        return True
    except Exception as exc:
        logger.error("[FCM] Send failed: %s", exc)
        return False


# ---------------------------------------------------------------------------
# Level 01 — Routine: proximity trigger (FR-NOTIF-01)
# ---------------------------------------------------------------------------

_PROXIMITY_M = 500  # metres
_PROXIMITY_COOLDOWN = 600  # seconds — don't re-notify same stop within 10 min


async def notify_proximity(vehicle_id: str, lat: float, lng: float, db, redis) -> None:
    """Push to parent when bus is within 500m of their child's stop."""
    try:
        from sqlalchemy import select
        from app.models.child import Child
        from app.models.route import Route
        from app.models.user import User
        from app.models.vehicle import Vehicle

        v_result = await db.execute(select(Vehicle).where(Vehicle.vehicle_id == vehicle_id))
        vehicle = v_result.scalar_one_or_none()
        if not vehicle:
            return

        children_result = await db.execute(
            select(Child).where(Child.vehicle_id == vehicle.id, Child.is_active.is_(True))
        )
        children = list(children_result.scalars().all())
        if not children:
            return

        route_result = await db.execute(
            select(Route).where(Route.vehicle_id == vehicle.id, Route.is_active.is_(True))
        )
        route = route_result.scalar_one_or_none()
        if not route or not route.stop_sequence:
            return

        stops_by_id = {s.get("name", ""): s for s in route.stop_sequence if isinstance(s, dict)}

        for child in children:
            stop = stops_by_id.get(child.stop_id)
            if not stop:
                continue
            stop_lat = stop.get("lat") or stop.get("latitude")
            stop_lng = stop.get("lng") or stop.get("longitude")
            if stop_lat is None or stop_lng is None:
                continue

            dist = _haversine_m(lat, lng, float(stop_lat), float(stop_lng))
            if dist > _PROXIMITY_M:
                continue

            cooldown_key = f"notif:proximity:{vehicle_id}:{child.id}"
            if await redis.exists(cooldown_key):
                continue
            await redis.set(cooldown_key, "1", ex=_PROXIMITY_COOLDOWN)

            parent_result = await db.execute(select(User).where(User.id == child.parent_id))
            parent = parent_result.scalar_one_or_none()
            if not parent or not parent.fcm_token:
                continue

            await send_fcm(
                token=parent.fcm_token,
                title="Bus arriving soon",
                body=f"{child.name}'s bus is {int(dist)}m away — head to the stop.",
                data={"vehicle_id": vehicle_id, "child_id": str(child.id)},
            )
    except Exception as exc:
        logger.error("[NOTIF] proximity check failed: %s", exc)


# ---------------------------------------------------------------------------
# Level 02 — Heads-Up: route deviation alert (FR-NOTIF-02)
# ---------------------------------------------------------------------------

_DEVIATION_M = 300  # metres
_DEVIATION_COOLDOWN = 120  # seconds — alert admins at most every 2 min per vehicle


async def check_route_deviation(vehicle_id: str, lat: float, lng: float, db, redis) -> None:
    """Alert school admins if vehicle is > 300m off its stored route polyline."""
    try:
        cooldown_key = f"notif:deviation:{vehicle_id}"
        if await redis.exists(cooldown_key):
            return

        from sqlalchemy import select
        from app.models.route import Route
        from app.models.vehicle import Vehicle
        from app.models.user import User, UserRole

        v_result = await db.execute(select(Vehicle).where(Vehicle.vehicle_id == vehicle_id))
        vehicle = v_result.scalar_one_or_none()
        if not vehicle:
            return

        route_result = await db.execute(
            select(Route).where(Route.vehicle_id == vehicle.id, Route.is_active.is_(True))
        )
        route = route_result.scalar_one_or_none()
        if not route or not route.polyline_json:
            return

        points = route.polyline_json.get("points") or route.polyline_json.get("coordinates") or []
        if not points:
            return

        min_dist = min(
            _haversine_m(lat, lng, float(p[1] if isinstance(p, list) else p.get("lat", 0)),
                         float(p[0] if isinstance(p, list) else p.get("lng", 0)))
            for p in points
        )

        if min_dist <= _DEVIATION_M:
            return

        await redis.set(cooldown_key, "1", ex=_DEVIATION_COOLDOWN)

        admins_result = await db.execute(
            select(User).where(
                User.school_id == vehicle.school_id,
                User.role == UserRole.school_admin,
                User.is_active.is_(True),
            )
        )
        admins = list(admins_result.scalars().all())
        for admin in admins:
            if not admin.fcm_token:
                continue
            await send_fcm(
                token=admin.fcm_token,
                title="Route deviation detected",
                body=f"Vehicle {vehicle_id} is {int(min_dist)}m off its assigned route.",
                data={"vehicle_id": vehicle_id, "deviation_m": str(int(min_dist))},
            )
    except Exception as exc:
        logger.error("[NOTIF] deviation check failed: %s", exc)


# ---------------------------------------------------------------------------
# Level 02 — Heads-Up: signal lost (FR-GPS-04 / FR-NOTIF-03)
# ---------------------------------------------------------------------------

async def notify_signal_lost(vehicle_id: str, db) -> None:
    """Alert school admins when a driver's GPS goes silent for > 30s."""
    try:
        from sqlalchemy import select
        from app.models.vehicle import Vehicle
        from app.models.user import User, UserRole

        v_result = await db.execute(select(Vehicle).where(Vehicle.vehicle_id == vehicle_id))
        vehicle = v_result.scalar_one_or_none()
        if not vehicle:
            return

        admins_result = await db.execute(
            select(User).where(
                User.school_id == vehicle.school_id,
                User.role == UserRole.school_admin,
                User.is_active.is_(True),
            )
        )
        admins = list(admins_result.scalars().all())
        for admin in admins:
            if not admin.fcm_token:
                continue
            await send_fcm(
                token=admin.fcm_token,
                title="Signal lost",
                body=f"Vehicle {vehicle_id} has not sent a GPS fix for over 30 seconds.",
                data={"vehicle_id": vehicle_id, "alert": "signal_lost"},
            )
    except Exception as exc:
        logger.error("[NOTIF] signal_lost notification failed: %s", exc)


# ---------------------------------------------------------------------------
# Level 04 — Incident (FR-DRV-05 / FR-NOTIF-06)
# ---------------------------------------------------------------------------

async def notify_incident(vehicle_id: str, driver_name: str, db) -> None:
    """Broadcast an incident alert to all admins + parents on this vehicle."""
    try:
        from sqlalchemy import select
        from app.models.child import Child
        from app.models.vehicle import Vehicle
        from app.models.user import User, UserRole

        v_result = await db.execute(select(Vehicle).where(Vehicle.vehicle_id == vehicle_id))
        vehicle = v_result.scalar_one_or_none()
        if not vehicle:
            return

        # Notify all admins
        admins_result = await db.execute(
            select(User).where(
                User.school_id == vehicle.school_id,
                User.role == UserRole.school_admin,
                User.is_active.is_(True),
            )
        )
        recipients = list(admins_result.scalars().all())

        # Notify all parents of children on this vehicle
        children_result = await db.execute(
            select(Child).where(Child.vehicle_id == vehicle.id, Child.is_active.is_(True))
        )
        parent_ids = {c.parent_id for c in children_result.scalars().all()}
        if parent_ids:
            parents_result = await db.execute(
                select(User).where(User.id.in_(parent_ids), User.is_active.is_(True))
            )
            recipients.extend(parents_result.scalars().all())

        title = "Safety incident reported"
        body = (
            f"An incident has been reported on vehicle {vehicle_id}. "
            f"Driver {driver_name} has triggered an emergency alert. "
            "Dispatch is responding. Please stay near your phone."
        )
        for user in recipients:
            if not user.fcm_token:
                continue
            await send_fcm(token=user.fcm_token, title=title, body=body,
                           data={"vehicle_id": vehicle_id, "alert": "incident"})
    except Exception as exc:
        logger.error("[NOTIF] incident notification failed: %s", exc)


# ---------------------------------------------------------------------------
# Geometry helper
# ---------------------------------------------------------------------------

def _haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    R = 6_371_000  # Earth radius in metres
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))
