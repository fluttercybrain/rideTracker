"""Tests for school-admin endpoints: vehicles, routes, drivers, parents, dashboard."""
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.route import Route, RouteDirection
from app.models.user import User, UserRole
from app.models.vehicle import Vehicle, VehicleStatus, VehicleType
from tests.conftest import (
    ADMIN_ID,
    CHILD_ID,
    DRIVER_ID,
    ROUTE_UUID,
    SCHOOL_ID,
    USER_ID_2,
    VEHICLE_UUID,
    make_db_mock,
    make_user,
    scalar_result,
)


def _make_vehicle(vehicle_id: str = "pb_10_ab_1234") -> MagicMock:
    v = MagicMock(spec=Vehicle)
    v.id = VEHICLE_UUID
    v.vehicle_id = vehicle_id
    v.school_id = SCHOOL_ID
    v.number_plate = "PB-10-AB-1234"
    v.vehicle_type = VehicleType.bus
    v.capacity = 40
    v.status = VehicleStatus.active
    v.driver_id = None
    v.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return v


def _make_route(vehicle_uuid: uuid.UUID = VEHICLE_UUID) -> MagicMock:
    r = MagicMock(spec=Route)
    r.id = ROUTE_UUID
    r.name = "Route A - Morning"
    r.direction = RouteDirection.AM
    r.vehicle_id = vehicle_uuid
    r.school_id = SCHOOL_ID
    r.stop_sequence = [{"name": "Stop 1", "lat": 30.7, "lng": 76.7}]
    r.polyline_json = {}
    r.is_active = True
    r.total_km = None
    r.est_duration_min = None
    r.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return r


def _make_db_user(role: UserRole, user_id: uuid.UUID | None = None) -> MagicMock:
    from app.core.security import hash_password
    u = MagicMock(spec=User)
    u.id = user_id or uuid.uuid4()
    u.role = role
    u.school_id = SCHOOL_ID
    u.is_active = True
    u.full_name = "Test Driver" if role == UserRole.driver else "Test Parent"
    u.email = None
    u.phone = "+919000000099"
    u.hashed_password = hash_password("Temp123!")
    u.invited_at = datetime.now(timezone.utc)
    u.first_login_at = None
    u.last_login_at = None
    u.created_at = datetime.now(timezone.utc)
    return u


# ── Dashboard ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_dashboard_returns_counts(admin_client):
    db = admin_client._mock_db
    # Each count query returns 3
    count_result = MagicMock()
    count_result.scalar = MagicMock(return_value=3)
    db.execute = AsyncMock(return_value=count_result)

    resp = await admin_client.get("/api/admin/dashboard")
    assert resp.status_code == 200
    body = resp.json()
    assert "total_vehicles" in body
    assert "active_drivers" in body


# ── Vehicles ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_vehicle_success(admin_client):
    db = admin_client._mock_db
    vehicle = _make_vehicle()

    # First execute (check duplicate) returns None; second (refresh) not needed
    db.execute = AsyncMock(return_value=scalar_result(None))
    db.flush = AsyncMock()

    async def mock_refresh(obj):
        obj.id = VEHICLE_UUID
        obj.vehicle_id = "pb_10_ab_1234"
        obj.number_plate = "PB-10-AB-1234"
        obj.vehicle_type = VehicleType.bus
        obj.capacity = 40
        obj.status = VehicleStatus.active
        obj.school_id = SCHOOL_ID
        obj.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    db.refresh = AsyncMock(side_effect=mock_refresh)

    resp = await admin_client.post(
        "/api/admin/vehicles",
        json={"number_plate": "PB-10-AB-1234", "type": "bus", "capacity": 40},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["number_plate"] == "PB-10-AB-1234"
    assert body["type"] == "bus"
    assert body["capacity"] == 40


@pytest.mark.asyncio
async def test_create_vehicle_invalid_type(admin_client):
    resp = await admin_client.post(
        "/api/admin/vehicles",
        json={"number_plate": "PB-10-AB-1234", "type": "helicopter", "capacity": 40},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_get_vehicle_found(admin_client):
    db = admin_client._mock_db
    vehicle = _make_vehicle()
    db.execute = AsyncMock(return_value=scalar_result(vehicle))

    resp = await admin_client.get("/api/admin/vehicles/pb_10_ab_1234")
    assert resp.status_code == 200
    assert resp.json()["vehicle_id"] == "pb_10_ab_1234"


@pytest.mark.asyncio
async def test_get_vehicle_not_found(admin_client):
    db = admin_client._mock_db
    db.execute = AsyncMock(return_value=scalar_result(None))

    resp = await admin_client.get("/api/admin/vehicles/ghost_vehicle")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_list_vehicles(admin_client):
    db = admin_client._mock_db
    vehicles = [_make_vehicle("bus_001"), _make_vehicle("bus_002")]
    result = MagicMock()
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=vehicles)))
    db.execute = AsyncMock(return_value=result)

    resp = await admin_client.get("/api/admin/vehicles")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


# ── Routes ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_route_success(admin_client):
    db = admin_client._mock_db
    vehicle = _make_vehicle()
    route = _make_route()

    call_count = 0

    async def mock_execute(stmt):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return scalar_result(vehicle)  # vehicle lookup
        return scalar_result(None)

    db.execute = AsyncMock(side_effect=mock_execute)
    db.flush = AsyncMock()

    async def mock_refresh(obj):
        obj.id = ROUTE_UUID
        obj.name = "Route A - Morning"
        obj.direction = RouteDirection.AM
        obj.vehicle_id = VEHICLE_UUID
        obj.school_id = SCHOOL_ID
        obj.stop_sequence = [{"name": "Stop 1", "lat": 30.7, "lng": 76.7}]
        obj.is_active = True
        obj.total_km = None
        obj.est_duration_min = None
        obj.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    db.refresh = AsyncMock(side_effect=mock_refresh)

    resp = await admin_client.post(
        "/api/admin/routes",
        json={
            "name": "Route A - Morning",
            "direction": "AM",
            "vehicle_id": "pb_10_ab_1234",
            "stop_sequence": [{"name": "Stop 1", "lat": 30.7, "lng": 76.7}],
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["name"] == "Route A - Morning"
    assert body["direction"] == "AM"
    assert body["vehicle_id"] == "pb_10_ab_1234"


@pytest.mark.asyncio
async def test_create_route_unknown_vehicle(admin_client):
    db = admin_client._mock_db
    db.execute = AsyncMock(return_value=scalar_result(None))

    resp = await admin_client.post(
        "/api/admin/routes",
        json={"name": "Route X", "direction": "AM", "vehicle_id": "ghost_bus"},
    )
    assert resp.status_code == 404
    assert "ghost_bus" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_get_route_by_vehicle(admin_client):
    db = admin_client._mock_db
    vehicle = _make_vehicle()
    route = _make_route()

    call_count = 0

    async def mock_execute(stmt):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return scalar_result(vehicle)
        return scalar_result(route)

    db.execute = AsyncMock(side_effect=mock_execute)

    resp = await admin_client.get("/api/admin/routes/pb_10_ab_1234")
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Route A - Morning"
    assert body["vehicle_id"] == "pb_10_ab_1234"


@pytest.mark.asyncio
async def test_get_route_no_active_route(admin_client):
    db = admin_client._mock_db
    vehicle = _make_vehicle()
    call_count = 0

    async def mock_execute(stmt):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return scalar_result(vehicle)
        return scalar_result(None)

    db.execute = AsyncMock(side_effect=mock_execute)

    resp = await admin_client.get("/api/admin/routes/pb_10_ab_1234")
    assert resp.status_code == 404


# ── Drivers ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_drivers(admin_client):
    db = admin_client._mock_db
    drivers = [_make_db_user(UserRole.driver, DRIVER_ID)]
    result = MagicMock()
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=drivers)))
    db.execute = AsyncMock(return_value=result)

    resp = await admin_client.get("/api/admin/drivers")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


@pytest.mark.asyncio
async def test_create_driver_success(admin_client):
    db = admin_client._mock_db
    # phone uniqueness check → None; then add/flush/refresh
    db.execute = AsyncMock(return_value=scalar_result(None))
    db.flush = AsyncMock()

    driver = _make_db_user(UserRole.driver, DRIVER_ID)

    async def mock_refresh(obj):
        obj.id = DRIVER_ID
        obj.full_name = "Raj Kumar"
        obj.phone = "+919876543210"
        obj.email = None
        obj.role = UserRole.driver
        obj.school_id = SCHOOL_ID
        obj.is_active = True
        obj.invited_at = datetime.now(timezone.utc)
        obj.first_login_at = None
        obj.last_login_at = None
        obj.created_at = datetime.now(timezone.utc)

    db.refresh = AsyncMock(side_effect=mock_refresh)

    resp = await admin_client.post(
        "/api/admin/drivers",
        json={"full_name": "Raj Kumar", "phone": "+919876543210"},
    )
    assert resp.status_code == 201
    assert resp.json()["full_name"] == "Raj Kumar"
    assert resp.json()["role"] == "driver"


@pytest.mark.asyncio
async def test_create_driver_duplicate_phone(admin_client):
    db = admin_client._mock_db
    existing_user = _make_db_user(UserRole.driver)
    db.execute = AsyncMock(return_value=scalar_result(existing_user))

    resp = await admin_client.post(
        "/api/admin/drivers",
        json={"full_name": "Raj Kumar", "phone": "+919876543210"},
    )
    assert resp.status_code == 409
    assert "Phone" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_suspend_driver(admin_client):
    db = admin_client._mock_db
    driver = _make_db_user(UserRole.driver, DRIVER_ID)

    async def mock_execute(stmt):
        return scalar_result(driver)

    db.execute = AsyncMock(side_effect=mock_execute)
    db.flush = AsyncMock()

    async def mock_refresh(obj):
        obj.id = DRIVER_ID
        obj.full_name = "Raj Kumar"
        obj.phone = "+919876543210"
        obj.email = None
        obj.role = UserRole.driver
        obj.school_id = SCHOOL_ID
        obj.is_active = False
        obj.invited_at = None
        obj.first_login_at = None
        obj.last_login_at = None
        obj.created_at = datetime.now(timezone.utc)

    db.refresh = AsyncMock(side_effect=mock_refresh)

    resp = await admin_client.delete(f"/api/admin/drivers/{DRIVER_ID}/suspend")
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False


# ── Parents ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_parents(admin_client):
    db = admin_client._mock_db
    parents = [_make_db_user(UserRole.parent)]
    result = MagicMock()
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=parents)))
    db.execute = AsyncMock(return_value=result)

    resp = await admin_client.get("/api/admin/parents")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_create_parent_success(admin_client):
    db = admin_client._mock_db
    db.execute = AsyncMock(return_value=scalar_result(None))
    db.flush = AsyncMock()

    async def mock_refresh(obj):
        obj.id = USER_ID_2
        obj.full_name = "Priya Sharma"
        obj.phone = "+919888888888"
        obj.email = None
        obj.role = UserRole.parent
        obj.school_id = SCHOOL_ID
        obj.is_active = True
        obj.invited_at = datetime.now(timezone.utc)
        obj.first_login_at = None
        obj.last_login_at = None
        obj.created_at = datetime.now(timezone.utc)

    db.refresh = AsyncMock(side_effect=mock_refresh)

    resp = await admin_client.post(
        "/api/admin/parents",
        json={"full_name": "Priya Sharma", "phone": "+919888888888"},
    )
    assert resp.status_code == 201
    assert resp.json()["role"] == "parent"


# ── User management ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_all_users(admin_client):
    db = admin_client._mock_db
    users = [_make_db_user(UserRole.driver), _make_db_user(UserRole.parent)]
    result = MagicMock()
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=users)))
    db.execute = AsyncMock(return_value=result)

    resp = await admin_client.get("/api/admin/users")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_list_users_filter_by_role(admin_client):
    db = admin_client._mock_db
    drivers = [_make_db_user(UserRole.driver)]
    result = MagicMock()
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=drivers)))
    db.execute = AsyncMock(return_value=result)

    resp = await admin_client.get("/api/admin/users?role=driver")
    assert resp.status_code == 200


# ── Password reset ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_reset_password(admin_client):
    db = admin_client._mock_db
    user = _make_db_user(UserRole.driver, DRIVER_ID)
    db.execute = AsyncMock(return_value=scalar_result(user))
    db.flush = AsyncMock()

    resp = await admin_client.post(f"/api/admin/users/{DRIVER_ID}/reset-password")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "temp_pin" not in body  # PIN delivered via SMS only, never in API response


# ── Provisioning log ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_provisioning_log(admin_client):
    from app.models.user_provisioning_log import UserProvisioningLog, ProvisioningAction, ActorRole
    db = admin_client._mock_db
    log_entry = MagicMock(spec=UserProvisioningLog)
    log_entry.id = uuid.uuid4()
    log_entry.action = ProvisioningAction.created
    log_entry.actor_id = ADMIN_ID
    log_entry.actor_role = ActorRole.school_admin
    log_entry.target_user_id = DRIVER_ID
    log_entry.target_role = "driver"
    log_entry.school_id = SCHOOL_ID
    log_entry.ip_address = "127.0.0.1"
    log_entry.notes = None
    log_entry.created_at = datetime.now(timezone.utc)

    result = MagicMock()
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[log_entry])))
    db.execute = AsyncMock(return_value=result)

    resp = await admin_client.get("/api/admin/provisioning-log")
    assert resp.status_code == 200
    entries = resp.json()
    assert len(entries) == 1
    assert entries[0]["actor_role"] == "school_admin"


# ── Role guard ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_admin_endpoint_rejects_driver_role(driver_client):
    resp = await driver_client.get("/api/admin/drivers")
    assert resp.status_code == 403
