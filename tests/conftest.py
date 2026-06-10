"""
Shared test fixtures.

Tests use httpx.AsyncClient (ASGI transport) with FastAPI dependency overrides
so no live database or Redis is needed for any test.
"""
import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.database import get_db
from app.core.redis_client import get_redis
from app.core.security import create_access_token
from app.dependencies import get_current_user
from app.main import app
from app.models.user import User, UserRole

# ── Stable test IDs ───────────────────────────────────────────────────────────
SCHOOL_ID = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
ADMIN_ID   = uuid.UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
DRIVER_ID  = uuid.UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
PARENT_ID  = uuid.UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")
VEHICLE_UUID = uuid.UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")
ROUTE_UUID   = uuid.UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")
CHILD_ID     = uuid.UUID("11111111-1111-1111-1111-111111111111")
USER_ID_2    = uuid.UUID("22222222-2222-2222-2222-222222222222")


# ── User factory ──────────────────────────────────────────────────────────────

def make_user(
    role: UserRole,
    user_id: uuid.UUID | None = None,
    school_id: uuid.UUID | None = None,
) -> MagicMock:
    u = MagicMock(spec=User)
    u.id = user_id or uuid.uuid4()
    u.role = role
    u.school_id = school_id or SCHOOL_ID
    u.is_active = True
    u.full_name = f"Test {role.value.replace('_', ' ').title()}"
    u.email = f"{role.value}@test.com"
    u.phone = "+919000000001"
    u.hashed_password = "hash"
    u.invited_at = None
    u.first_login_at = None
    u.last_login_at = None
    u.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return u


# ── JWT helpers ───────────────────────────────────────────────────────────────

def admin_token() -> str:
    return f"Bearer {create_access_token(str(ADMIN_ID), 'school_admin')}"


def driver_token() -> str:
    return f"Bearer {create_access_token(str(DRIVER_ID), 'driver')}"


def parent_token() -> str:
    return f"Bearer {create_access_token(str(PARENT_ID), 'parent')}"


# ── DB session mock ───────────────────────────────────────────────────────────

def make_db_mock() -> AsyncMock:
    """Return an AsyncMock that mimics AsyncSession well enough for service calls."""
    db = AsyncMock()
    # execute().scalar_one_or_none() chain
    db.execute = AsyncMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    return db


def scalar_result(value) -> AsyncMock:
    """Wrap value so db.execute(...).scalar_one_or_none() returns it."""
    result = MagicMock()
    result.scalar_one_or_none = MagicMock(return_value=value)
    result.scalar = MagicMock(return_value=value)
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
    result.first = MagicMock(return_value=value)
    return result


# ── App client fixtures ───────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def admin_client() -> AsyncGenerator[AsyncClient, None]:
    """HTTP client authenticated as school_admin; DB and Redis mocked."""
    mock_admin = make_user(UserRole.school_admin, ADMIN_ID, SCHOOL_ID)
    mock_db = make_db_mock()
    mock_redis = AsyncMock()

    app.dependency_overrides[get_current_user] = lambda: mock_admin
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_redis] = lambda: mock_redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        client.headers["Authorization"] = admin_token()
        client._mock_db = mock_db          # expose for per-test config
        client._mock_redis = mock_redis
        client._mock_admin = mock_admin
        yield client

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def driver_client() -> AsyncGenerator[AsyncClient, None]:
    mock_driver = make_user(UserRole.driver, DRIVER_ID, SCHOOL_ID)
    mock_db = make_db_mock()
    mock_redis = AsyncMock()

    app.dependency_overrides[get_current_user] = lambda: mock_driver
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_redis] = lambda: mock_redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        client.headers["Authorization"] = driver_token()
        client._mock_db = mock_db
        client._mock_redis = mock_redis
        client._mock_driver = mock_driver
        yield client

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def parent_client() -> AsyncGenerator[AsyncClient, None]:
    mock_parent = make_user(UserRole.parent, PARENT_ID, SCHOOL_ID)
    mock_db = make_db_mock()
    mock_redis = AsyncMock()

    app.dependency_overrides[get_current_user] = lambda: mock_parent
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_redis] = lambda: mock_redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        client.headers["Authorization"] = parent_token()
        client._mock_db = mock_db
        client._mock_redis = mock_redis
        client._mock_parent = mock_parent
        yield client

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def anon_client() -> AsyncGenerator[AsyncClient, None]:
    """Unauthenticated client — DB mocked, no auth override."""
    mock_db = make_db_mock()

    app.dependency_overrides[get_db] = lambda: mock_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        client._mock_db = mock_db
        yield client

    app.dependency_overrides.clear()
