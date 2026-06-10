"""
Unit tests for the location processing service.

Run with:
    pytest tests/ -v
"""
import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.modules.location.service import _haversine_meters, process_location
from app.schemas.location import LocationPayload


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _payload(**overrides) -> LocationPayload:
    defaults = dict(
        vehicleId="bus_001",
        latitude=30.708838,
        longitude=76.702794,
        accuracy=10.0,
        speed=5.0,
        heading=90.0,
        timestamp=datetime.now(timezone.utc),
    )
    return LocationPayload(**(defaults | overrides))


def _redis_mock(cached: dict | None = None) -> AsyncMock:
    m = AsyncMock()
    m.get = AsyncMock(return_value=json.dumps(cached) if cached else None)
    m.set = AsyncMock()
    m.publish = AsyncMock()
    return m


# ---------------------------------------------------------------------------
# Haversine
# ---------------------------------------------------------------------------

def test_haversine_zero_distance():
    assert _haversine_meters(30.0, 76.0, 30.0, 76.0) == pytest.approx(0.0)


def test_haversine_known_distance():
    # ~1 degree latitude ≈ 111 km
    dist = _haversine_meters(30.0, 76.0, 31.0, 76.0)
    assert 110_000 < dist < 112_000


def test_haversine_small_movement():
    # Movement of a few metres
    dist = _haversine_meters(30.708838, 76.702794, 30.708848, 76.702804)
    assert dist < 2  # definitely under 2 metres


# ---------------------------------------------------------------------------
# Accuracy gate
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_rejects_poor_accuracy():
    """Accuracy > MAX_ACCURACY_METERS must raise HTTP 422."""
    from fastapi import HTTPException

    bg = MagicMock()
    bg.add_task = MagicMock()

    with pytest.raises(HTTPException) as exc_info:
        await process_location(_payload(accuracy=25.0), bg)

    assert exc_info.value.status_code == 422
    assert "accuracy" in exc_info.value.detail.lower()


# ---------------------------------------------------------------------------
# Movement filter
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_skips_when_no_movement():
    """Update should be skipped if moved < 10 m AND elapsed < 5 s."""
    prev = {
        "vehicleId": "bus_001",
        "latitude": 30.708838,
        "longitude": 76.702794,
        "accuracy": 10.0,
        "speed": 0,
        "heading": 0,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    payload = _payload(
        latitude=30.708839,   # ~1 m away
        longitude=76.702795,
    )

    bg = MagicMock()
    bg.add_task = MagicMock()

    with patch("app.modules.location.service.get_redis", new=AsyncMock(return_value=_redis_mock(prev))):
        result = await process_location(payload, bg)

    assert result.status == "skipped"
    bg.add_task.assert_not_called()


@pytest.mark.asyncio
async def test_accepts_sufficient_movement():
    """Update should be accepted if moved ≥ 10 m."""
    prev = {
        "vehicleId": "bus_001",
        "latitude": 30.708838,
        "longitude": 76.702794,
        "accuracy": 10.0,
        "speed": 0,
        "heading": 0,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    # Move ~15 m north
    payload = _payload(latitude=30.708973, longitude=76.702794)

    bg = MagicMock()
    bg.add_task = MagicMock()

    mock_redis = _redis_mock(prev)
    with patch("app.modules.location.service.get_redis", new=AsyncMock(return_value=mock_redis)):
        result = await process_location(payload, bg)

    assert result.status == "ok"
    assert result.published is True
    mock_redis.publish.assert_awaited_once()
    bg.add_task.assert_called_once()


@pytest.mark.asyncio
async def test_accepts_first_fix():
    """First fix for a vehicle (nothing cached) should always be accepted."""
    bg = MagicMock()
    bg.add_task = MagicMock()

    mock_redis = _redis_mock(cached=None)
    with patch("app.modules.location.service.get_redis", new=AsyncMock(return_value=mock_redis)):
        result = await process_location(_payload(), bg)

    assert result.status == "ok"
    mock_redis.set.assert_awaited_once()
    mock_redis.publish.assert_awaited_once()


# ---------------------------------------------------------------------------
# REST fallback
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_latest_location_returns_cache():
    from app.modules.location.service import get_latest_location

    cached = {
        "vehicleId": "bus_001",
        "latitude": 30.708838,
        "longitude": 76.702794,
        "accuracy": 8.0,
        "speed": 12.3,
        "heading": 180.0,
        "timestamp": "2026-04-14T09:15:30+00:00",
    }

    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(return_value=json.dumps(cached))

    with patch("app.modules.location.service.get_redis", new=AsyncMock(return_value=mock_redis)):
        result = await get_latest_location("bus_001")

    assert result.vehicleId == "bus_001"
    assert result.latitude == pytest.approx(30.708838)
    assert result.source == "cache"


@pytest.mark.asyncio
async def test_get_latest_location_raises_404_when_missing():
    from fastapi import HTTPException

    from app.modules.location.service import get_latest_location

    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(return_value=None)

    with patch("app.modules.location.service.get_redis", new=AsyncMock(return_value=mock_redis)):
        with pytest.raises(HTTPException) as exc_info:
            await get_latest_location("ghost_vehicle")

    assert exc_info.value.status_code == 404
