"""Tests for parent endpoints: home, children, schedule, absent."""
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models.child import Child
from app.models.route import Route, RouteDirection
from app.models.vehicle import Vehicle, VehicleStatus, VehicleType
from tests.conftest import CHILD_ID, PARENT_ID, ROUTE_UUID, SCHOOL_ID, VEHICLE_UUID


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
    r.stop_sequence = [{"name": "Sector 17", "lat": 30.7, "lng": 76.7, "arrival_time": "07:30"}]
    r.is_active = True
    r.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return r


def _make_child(stop_id: str = "Sector 17") -> MagicMock:
    c = MagicMock(spec=Child)
    c.id = CHILD_ID
    c.name = "Amara"
    c.school_id = SCHOOL_ID
    c.vehicle_id = VEHICLE_UUID
    c.stop_id = stop_id
    c.parent_id = PARENT_ID
    c.is_active = True
    c.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return c


# ── GET /api/parent/home ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_parent_home_with_children(parent_client):
    db = parent_client._mock_db
    redis = parent_client._mock_redis

    child = _make_child()
    vehicle = _make_vehicle()

    call_count = 0

    async def mock_execute(stmt):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # children query
            r = MagicMock()
            r.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[child])))
            return r
        # vehicle query
        r = MagicMock()
        r.scalar_one_or_none = MagicMock(return_value=vehicle)
        return r

    db.execute = AsyncMock(side_effect=mock_execute)
    redis.get = AsyncMock(return_value=None)  # no cached position

    resp = await parent_client.get("/api/parent/home")
    assert resp.status_code == 200
    body = resp.json()
    assert body["children_count"] == 1
    assert body["vehicle_id"] == "bus_001"


@pytest.mark.asyncio
async def test_parent_home_no_children(parent_client):
    db = parent_client._mock_db
    result = MagicMock()
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
    db.execute = AsyncMock(return_value=result)

    resp = await parent_client.get("/api/parent/home")
    assert resp.status_code == 200
    body = resp.json()
    assert body["children_count"] == 0
    assert body["vehicle_id"] is None


# ── GET /api/parent/children ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_children_returns_list(parent_client):
    db = parent_client._mock_db
    child = _make_child()
    route = _make_route()

    # get_children uses a single JOIN query returning (Child, vehicle_id, route_name) rows
    row = MagicMock()
    row.Child = child
    row.vehicle_id = "bus_001"
    row.name = route.name
    r = MagicMock()
    r.all = MagicMock(return_value=[row])
    db.execute = AsyncMock(return_value=r)

    resp = await parent_client.get("/api/parent/children")
    assert resp.status_code == 200
    body = resp.json()
    assert "children" in body
    assert len(body["children"]) == 1
    child_data = body["children"][0]
    assert child_data["name"] == "Amara"
    assert child_data["vehicle_id"] == "bus_001"
    assert child_data["route_name"] == "Route A - Morning"


@pytest.mark.asyncio
async def test_get_children_empty(parent_client):
    db = parent_client._mock_db
    result = MagicMock()
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
    db.execute = AsyncMock(return_value=result)

    resp = await parent_client.get("/api/parent/children")
    assert resp.status_code == 200
    assert resp.json()["children"] == []


# ── GET /api/parent/schedule ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_schedule_with_data(parent_client):
    db = parent_client._mock_db
    child = _make_child()
    route = _make_route()

    call_count = 0

    async def mock_execute(stmt):
        nonlocal call_count
        call_count += 1
        r = MagicMock()
        if call_count == 1:
            r.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[child])))
        else:
            # schedule service uses scalars().all() for routes
            r.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[route])))
            r.scalar_one_or_none = MagicMock(return_value=route)
        return r

    db.execute = AsyncMock(side_effect=mock_execute)

    resp = await parent_client.get("/api/parent/schedule")
    assert resp.status_code == 200
    body = resp.json()
    assert "schedule" in body
    assert len(body["schedule"]) == 1
    item = body["schedule"][0]
    assert item["child_name"] == "Amara"
    assert item["direction"] == "AM"


@pytest.mark.asyncio
async def test_get_schedule_empty(parent_client):
    db = parent_client._mock_db
    result = MagicMock()
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
    db.execute = AsyncMock(return_value=result)

    resp = await parent_client.get("/api/parent/schedule")
    assert resp.status_code == 200
    assert resp.json()["schedule"] == []


# ── POST /api/parent/absent/{child_id} ───────────────────────────────────────

@pytest.mark.asyncio
async def test_mark_absent_success(parent_client):
    db = parent_client._mock_db
    child = _make_child()
    r = MagicMock()
    r.scalar_one_or_none = MagicMock(return_value=child)
    db.execute = AsyncMock(return_value=r)

    resp = await parent_client.post(f"/api/parent/absent/{CHILD_ID}")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_mark_absent_child_not_found(parent_client):
    db = parent_client._mock_db
    r = MagicMock()
    r.scalar_one_or_none = MagicMock(return_value=None)
    db.execute = AsyncMock(return_value=r)

    resp = await parent_client.post(f"/api/parent/absent/{CHILD_ID}")
    assert resp.status_code == 404


# ── Stub endpoints ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_parent_messages(parent_client):
    resp = await parent_client.get("/api/parent/messages")
    assert resp.status_code == 200
    assert "messages" in resp.json()


@pytest.mark.asyncio
async def test_parent_pickup_change(parent_client):
    resp = await parent_client.post(
        "/api/parent/pickup-change",
        json={"new_stop": "Sector 18"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "pending_approval"


# ── Role guard ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_driver_cannot_access_parent_home(driver_client):
    resp = await driver_client.get("/api/parent/home")
    assert resp.status_code == 403
