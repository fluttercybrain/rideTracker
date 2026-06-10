"""Tests for auth endpoints: login (all roles) and change-password."""
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone

import pytest

from app.core.security import hash_password
from app.models.user import User, UserRole
from tests.conftest import make_db_mock, scalar_result, ADMIN_ID, SCHOOL_ID


def _make_db_user(role: UserRole, password: str = "Password123") -> MagicMock:
    u = MagicMock(spec=User)
    u.id = ADMIN_ID
    u.role = role
    u.school_id = SCHOOL_ID
    u.is_active = True
    u.full_name = "Test User"
    u.email = f"{role.value}@ridetracker.dev"
    u.phone = "+919000000001"
    u.hashed_password = hash_password(password)
    u.invited_at = None
    u.first_login_at = None
    u.last_login_at = datetime.now(timezone.utc)
    u.created_at = datetime.now(timezone.utc)
    return u


# ── /auth/login ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_login_school_admin_success(anon_client):
    db = anon_client._mock_db
    user = _make_db_user(UserRole.school_admin)
    db.execute = AsyncMock(return_value=scalar_result(user))
    db.flush = AsyncMock()

    resp = await anon_client.post(
        "/auth/login",
        json={"email": "admin@ridetracker.dev", "password": "Password123"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["role"] == "school_admin"
    assert "access_token" in body


@pytest.mark.asyncio
async def test_login_wrong_password(anon_client):
    db = anon_client._mock_db
    user = _make_db_user(UserRole.school_admin)
    db.execute = AsyncMock(return_value=scalar_result(user))

    resp = await anon_client.post(
        "/auth/login",
        json={"email": "admin@ridetracker.dev", "password": "wrongpassword"},
    )
    assert resp.status_code == 401
    assert "Invalid credentials" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_login_user_not_found(anon_client):
    db = anon_client._mock_db
    db.execute = AsyncMock(return_value=scalar_result(None))

    resp = await anon_client.post(
        "/auth/login",
        json={"email": "nobody@ridetracker.dev", "password": "Password123"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_login_inactive_user(anon_client):
    db = anon_client._mock_db
    user = _make_db_user(UserRole.school_admin)
    user.is_active = False
    db.execute = AsyncMock(return_value=scalar_result(user))

    resp = await anon_client.post(
        "/auth/login",
        json={"email": "admin@ridetracker.dev", "password": "Password123"},
    )
    assert resp.status_code == 403
    assert "disabled" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_login_requires_email_or_phone(anon_client):
    resp = await anon_client.post(
        "/auth/login",
        json={"password": "Password123"},
    )
    assert resp.status_code == 422


# ── /api/driver/auth/login ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_driver_login_success(anon_client):
    db = anon_client._mock_db
    user = _make_db_user(UserRole.driver)
    db.execute = AsyncMock(return_value=scalar_result(user))
    db.flush = AsyncMock()

    resp = await anon_client.post(
        "/api/driver/auth/login",
        json={"email": "driver@ridetracker.dev", "password": "Password123"},
    )
    assert resp.status_code == 200
    assert resp.json()["role"] == "driver"


# ── /api/parent/auth/login ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_parent_login_success(anon_client):
    db = anon_client._mock_db
    user = _make_db_user(UserRole.parent)
    db.execute = AsyncMock(return_value=scalar_result(user))
    db.flush = AsyncMock()

    resp = await anon_client.post(
        "/api/parent/auth/login",
        json={"email": "parent@ridetracker.dev", "password": "Password123"},
    )
    assert resp.status_code == 200
    assert resp.json()["role"] == "parent"


# ── /auth/change-password ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_change_password_success(admin_client):
    db = admin_client._mock_db
    admin = admin_client._mock_admin
    admin.hashed_password = hash_password("Password123")
    db.flush = AsyncMock()

    resp = await admin_client.post(
        "/auth/change-password",
        json={"current_password": "Password123", "new_password": "NewPass456"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_change_password_wrong_current(admin_client):
    admin = admin_client._mock_admin
    admin.hashed_password = hash_password("Password123")

    resp = await admin_client.post(
        "/auth/change-password",
        json={"current_password": "wrongpass", "new_password": "NewPass456"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_change_password_too_short(admin_client):
    resp = await admin_client.post(
        "/auth/change-password",
        json={"current_password": "Password123", "new_password": "short"},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_change_password_requires_auth(anon_client):
    resp = await anon_client.post(
        "/auth/change-password",
        json={"current_password": "Password123", "new_password": "NewPass456"},
    )
    assert resp.status_code in (401, 403)
