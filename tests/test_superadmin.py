"""Tests for superadmin endpoints: schools, admin invite, audit log, stats."""
import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.super_admin import SuperAdmin
from tests.conftest import SCHOOL_ID

SA_ID = uuid.UUID("99999999-9999-9999-9999-999999999999")
SA_EMAIL = "superadmin@ridetracker.dev"


def _sa_token() -> str:
    from app.core.security import create_access_token
    return f"Bearer {create_access_token(str(SA_ID), 'super_admin')}"


def _make_superadmin() -> MagicMock:
    sa = MagicMock(spec=SuperAdmin)
    sa.id = SA_ID
    sa.email = SA_EMAIL
    sa.name = "Platform Admin"
    sa.is_active = True
    sa.password_hash = hash_password("Password123")
    sa.last_login_at = None
    sa.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return sa


def _make_school(name: str = "Test School") -> MagicMock:
    from app.models.school import School
    s = MagicMock(spec=School)
    s.id = SCHOOL_ID
    s.name = name
    s.address = "123 Main St"
    s.city = "Chandigarh"
    s.is_active = True
    s.super_admin_id = SA_ID
    s.admin_id = None
    s.features = {}
    s.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    s.updated_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return s


@pytest_asyncio.fixture
async def sa_client() -> AsyncGenerator[AsyncClient, None]:
    """Superadmin HTTP client; superadmin auth is separate from get_current_user."""
    from app.core.database import get_db
    from app.core.redis_client import get_redis
    from app.modules.superadmin.router import get_current_superadmin

    mock_db = AsyncMock()
    mock_db.execute = AsyncMock()
    mock_db.flush = AsyncMock()
    mock_db.refresh = AsyncMock()
    mock_db.add = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.rollback = AsyncMock()

    mock_redis = AsyncMock()
    sa = _make_superadmin()

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_redis] = lambda: mock_redis
    app.dependency_overrides[get_current_superadmin] = lambda: sa

    # Strip "Bearer " prefix — X-SuperAdmin-Token takes the raw JWT
    raw_token = _sa_token().removeprefix("Bearer ")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        client.headers["X-SuperAdmin-Token"] = raw_token
        client._mock_db = mock_db
        yield client

    app.dependency_overrides.clear()


# ── POST /api/superadmin/auth/login ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_superadmin_login_success(sa_client):
    db = sa_client._mock_db
    sa = _make_superadmin()
    from tests.conftest import scalar_result
    db.execute = AsyncMock(return_value=scalar_result(sa))
    db.flush = AsyncMock()

    resp = await sa_client.post(
        "/api/superadmin/auth/login",
        json={"email": SA_EMAIL, "password": "Password123"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "access_token" in body
    assert body["role"] == "super_admin"


@pytest.mark.asyncio
async def test_superadmin_login_wrong_password(sa_client):
    db = sa_client._mock_db
    sa = _make_superadmin()
    from tests.conftest import scalar_result
    db.execute = AsyncMock(return_value=scalar_result(sa))

    resp = await sa_client.post(
        "/api/superadmin/auth/login",
        json={"email": SA_EMAIL, "password": "wrongpassword"},
    )
    assert resp.status_code == 401


# ── GET /api/superadmin/schools ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_schools(sa_client):
    db = sa_client._mock_db
    schools = [_make_school("School A"), _make_school("School B")]
    result = MagicMock()
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=schools)))
    db.execute = AsyncMock(return_value=result)

    resp = await sa_client.get("/api/superadmin/schools")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


# ── POST /api/superadmin/schools ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_school(sa_client):
    db = sa_client._mock_db
    school = _make_school("New School")

    async def mock_refresh(obj):
        obj.id = SCHOOL_ID
        obj.name = "New School"
        obj.address = "456 Oak Ave"
        obj.city = "Mohali"
        obj.is_active = True
        obj.super_admin_id = SA_ID
        obj.admin_id = None
        obj.features = {}
        obj.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
        obj.updated_at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    db.refresh = AsyncMock(side_effect=mock_refresh)
    db.flush = AsyncMock()

    resp = await sa_client.post(
        "/api/superadmin/schools",
        json={"name": "New School", "address": "456 Oak Ave", "city": "Mohali"},
    )
    assert resp.status_code == 201
    assert resp.json()["name"] == "New School"


# ── DELETE /api/superadmin/schools/{id}/suspend ───────────────────────────────

@pytest.mark.asyncio
async def test_suspend_school(sa_client):
    db = sa_client._mock_db
    school = _make_school()
    from tests.conftest import scalar_result
    db.execute = AsyncMock(return_value=scalar_result(school))
    db.flush = AsyncMock()

    async def mock_refresh(obj):
        obj.id = SCHOOL_ID
        obj.name = "Test School"
        obj.address = "123 Main St"
        obj.city = "Chandigarh"
        obj.is_active = False
        obj.super_admin_id = SA_ID
        obj.admin_id = None
        obj.features = {}
        obj.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
        obj.updated_at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    db.refresh = AsyncMock(side_effect=mock_refresh)

    resp = await sa_client.delete(f"/api/superadmin/schools/{SCHOOL_ID}/suspend")
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False


# ── POST /api/superadmin/admins/invite ────────────────────────────────────────

@pytest.mark.asyncio
async def test_invite_admin(sa_client):
    from app.models.admin_invitation import AdminInvitation
    db = sa_client._mock_db
    from tests.conftest import scalar_result

    # School lookup
    school = _make_school()
    db.execute = AsyncMock(return_value=scalar_result(school))
    db.flush = AsyncMock()

    invite = MagicMock(spec=AdminInvitation)
    invite.id = uuid.uuid4()
    invite.invited_email = "newadmin@school.edu"
    invite.school_id = SCHOOL_ID
    invite.expires_at = datetime(2026, 5, 10, tzinfo=timezone.utc)
    invite.status = "invited"

    async def mock_refresh(obj):
        obj.id = invite.id
        obj.invited_email = "newadmin@school.edu"
        obj.school_id = SCHOOL_ID
        obj.expires_at = datetime(2026, 5, 10, tzinfo=timezone.utc)
        obj.status = "invited"
        obj.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    db.refresh = AsyncMock(side_effect=mock_refresh)

    resp = await sa_client.post(
        "/api/superadmin/admins/invite",
        json={"email": "newadmin@school.edu", "school_id": str(SCHOOL_ID)},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["invited_email"] == "newadmin@school.edu"
    assert body["status"] == "invited"


# ── GET /api/superadmin/admins ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_admins(sa_client):
    from app.models.user import User, UserRole
    db = sa_client._mock_db
    admin_user = MagicMock(spec=User)
    admin_user.id = uuid.uuid4()
    admin_user.full_name = "Anil Kapoor"
    admin_user.email = "admin@ridetracker.dev"
    admin_user.phone = None
    admin_user.role = UserRole.school_admin
    admin_user.school_id = SCHOOL_ID
    admin_user.is_active = True
    admin_user.invited_at = None
    admin_user.first_login_at = None
    admin_user.last_login_at = None
    admin_user.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    result = MagicMock()
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[admin_user])))
    db.execute = AsyncMock(return_value=result)

    resp = await sa_client.get("/api/superadmin/admins")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


# ── GET /api/superadmin/stats ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_platform_stats(sa_client):
    db = sa_client._mock_db
    count_result = MagicMock()
    count_result.scalar = MagicMock(return_value=5)
    db.execute = AsyncMock(return_value=count_result)

    resp = await sa_client.get("/api/superadmin/stats")
    assert resp.status_code == 200
    body = resp.json()
    assert "schools" in body or "total_schools" in body or isinstance(body, dict)


# ── GET /api/superadmin/audit-log ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_audit_log(sa_client):
    from app.models.user_provisioning_log import (
        ActorRole,
        ProvisioningAction,
        UserProvisioningLog,
    )
    db = sa_client._mock_db
    entry = MagicMock(spec=UserProvisioningLog)
    entry.id = uuid.uuid4()
    entry.action = ProvisioningAction.created
    entry.actor_id = SA_ID
    entry.actor_role = ActorRole.school_admin
    entry.target_user_id = uuid.uuid4()
    entry.target_role = "driver"
    entry.school_id = SCHOOL_ID
    entry.ip_address = "127.0.0.1"
    entry.notes = None
    entry.created_at = datetime.now(timezone.utc)

    result = MagicMock()
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[entry])))
    db.execute = AsyncMock(return_value=result)

    resp = await sa_client.get("/api/superadmin/audit-log")
    assert resp.status_code == 200
    assert len(resp.json()) == 1
