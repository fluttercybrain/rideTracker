"""Tests for driver endpoints: shift/today, shift/start, shift/end, assignment."""
import json
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models.route import Route, RouteDirection
from app.models.user import UserRole
from app.models.vehicle import Vehicle, VehicleStatus, VehicleType
from tests.conftest import DRIVER_ID, ROUTE_UUID, SCHOOL_ID, VEHICLE_UUID, make_user


def _make_vehicle() -> MagicMock:
    v = MagicMock(spec=Vehicle)
    v.id = VEHICLE_UUID
    v.vehicle_id = "bus_001"
    v.school_id = SCHOOL_ID
    v.number_plate = "PB-10-AB-1234"
    v.vehicle_type = VehicleType.bus
    v.capacity = 40
    v.status = VehicleStatus.active
    v.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return v


def _make_route() -> MagicMock:
    r = MagicMock(spec=Route)
    r.id = ROUTE_UUID
    r.name = "Route A - Morning"
    r.direction = RouteDirection.AM
    r.vehicle_id = VEHICLE_UUID
    r.school_id = SCHOOL_ID
    r.stop_sequence = [
        {"name": "Stop 1", "lat": 30.7, "lng": 76.7},
        {"name": "Stop 2", "lat": 30.8, "lng": 76.8},
    ]
    r.is_active = True
    r.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return r


# ── GET /api/driver/shift/today ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_shift_today_with_assignment(driver_client):
    from app.models.assignment import Assignment
    db = driver_client._mock_db

    vehicle = _make_vehicle()
    route = _make_route()
    assignment = MagicMock(spec=Assignment)
    assignment.vehicle_id = VEHICLE_UUID
    assignment.route_id = ROUTE_UUID
    assignment.user_id = DRIVER_ID
    assignment.is_active = True

    result = MagicMock()
    result.first = MagicMock(return_value=(assignment, vehicle, route))
    db.execute = AsyncMock(return_value=result)

    resp = await driver_client.get("/api/driver/shift/today")
    assert resp.status_code == 200
    body = resp.json()
    assert body["has_assignment"] is True
    assert body["vehicle_id"] == "bus_001"
    assert body["route_name"] == "Route A - Morning"
    assert body["stop_count"] == 2


@pytest.mark.asyncio
async def test_shift_today_no_assignment(driver_client):
    db = driver_client._mock_db
    result = MagicMock()
    result.first = MagicMock(return_value=None)
    db.execute = AsyncMock(return_value=result)

    resp = await driver_client.get("/api/driver/shift/today")
    assert resp.status_code == 200
    body = resp.json()
    assert body["has_assignment"] is False
    assert body["vehicle_id"] is None


# ── POST /api/driver/shift/start ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_shift_start_success(driver_client):
    db = driver_client._mock_db
    redis = driver_client._mock_redis

    # Assignment lookup
    from app.models.assignment import Assignment
    vehicle = _make_vehicle()
    route = _make_route()
    assignment = MagicMock(spec=Assignment)
    assignment.vehicle_id = VEHICLE_UUID
    assignment.route_id = ROUTE_UUID
    assignment.is_active = True

    result = MagicMock()
    result.first = MagicMock(return_value=(assignment, vehicle, route))
    db.execute = AsyncMock(return_value=result)

    redis.set = AsyncMock()

    resp = await driver_client.post("/api/driver/shift/start")
    assert resp.status_code == 200
    body = resp.json()
    assert body["vehicle_id"] == "bus_001"
    assert "started_at" in body
    redis.set.assert_awaited_once()


@pytest.mark.asyncio
async def test_shift_start_no_assignment_still_starts(driver_client):
    db = driver_client._mock_db
    redis = driver_client._mock_redis

    result = MagicMock()
    result.first = MagicMock(return_value=None)
    db.execute = AsyncMock(return_value=result)
    redis.set = AsyncMock()

    resp = await driver_client.post("/api/driver/shift/start")
    assert resp.status_code == 200
    # vehicle_id is "unassigned" when no assignment
    assert resp.json()["vehicle_id"] == "unassigned"


# ── POST /api/driver/shift/end ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_shift_end_with_active_shift(driver_client):
    redis = driver_client._mock_redis
    started = datetime(2026, 5, 8, 7, 0, 0, tzinfo=timezone.utc).isoformat()
    shift_data = json.dumps({
        "user_id": str(DRIVER_ID),
        "vehicle_id": "bus_001",
        "started_at": started,
    })
    redis.get = AsyncMock(return_value=shift_data)
    redis.delete = AsyncMock()

    resp = await driver_client.post("/api/driver/shift/end", json={"fix_count": 42})
    assert resp.status_code == 200
    body = resp.json()
    assert body["vehicle_id"] == "bus_001"
    assert body["fix_count"] == 42
    assert body["duration_minutes"] >= 0
    redis.delete.assert_awaited_once()


@pytest.mark.asyncio
async def test_shift_end_no_active_shift(driver_client):
    redis = driver_client._mock_redis
    redis.get = AsyncMock(return_value=None)

    resp = await driver_client.post("/api/driver/shift/end", json={"fix_count": 0})
    assert resp.status_code == 200
    body = resp.json()
    assert body["vehicle_id"] == "unknown"
    assert body["fix_count"] == 0


# ── GET /api/driver/me/assignment ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_driver_assignment_endpoint(driver_client):
    from app.models.assignment import Assignment
    db = driver_client._mock_db

    vehicle = _make_vehicle()
    route = _make_route()
    assignment = MagicMock(spec=Assignment)
    assignment.vehicle_id = VEHICLE_UUID
    assignment.route_id = ROUTE_UUID
    assignment.is_active = True

    result = MagicMock()
    result.first = MagicMock(return_value=(assignment, vehicle, route))
    db.execute = AsyncMock(return_value=result)

    resp = await driver_client.get("/api/driver/me/assignment")
    assert resp.status_code == 200
    body = resp.json()
    assert body["has_assignment"] is True
    assert body["vehicle_id"] == "bus_001"


# ── Stub endpoints still return 200 ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_driver_emergency(driver_client):
    resp = await driver_client.post("/api/driver/emergency")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_driver_messages(driver_client):
    resp = await driver_client.get("/api/driver/messages")
    assert resp.status_code == 200
    assert "messages" in resp.json()


# ── Role guard ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_parent_cannot_access_driver_shift(parent_client):
    resp = await parent_client.get("/api/driver/shift/today")
    assert resp.status_code == 403
