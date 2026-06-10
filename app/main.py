"""
Ride Tracker — FastAPI application entry-point.

Startup order:
  1. Import all SQLAlchemy models (populates Base.metadata).
  2. Run init_db() to create tables (dev) — use Alembic in production.
  3. Warm up the Redis connection pool.
  4. Mount all routers.
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.rate_limit import AuthRateLimitMiddleware

import app.models  # noqa: F401 — registers all ORM models with Base.metadata

from app.config import settings
from app.core.database import init_db
from app.core.redis_client import close_redis, get_redis
from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.driver.router import router as driver_router
from app.modules.parent.router import router as parent_router
from app.modules.superadmin.router import router as superadmin_router
from app.modules.vehicle_owner.router import router as vehicle_owner_router
from app.websocket.router import router as ws_router

logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Lifespan (startup / shutdown)
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("=== Ride Tracker %s starting ===", settings.APP_VERSION)

    try:
        await init_db()
        logger.info("PostgreSQL ready.")
    except Exception as exc:
        logger.warning("PostgreSQL unavailable at startup (%s) — start DB to enable persistence.", exc)

    try:
        redis = await get_redis()
        app.state.redis = redis
        logger.info("Redis ready.")
    except Exception as exc:
        app.state.redis = None
        logger.warning("Redis unavailable at startup (%s) — start Redis to enable real-time tracking.", exc)

    yield

    await close_redis()
    logger.info("=== Ride Tracker shutdown complete ===")


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "Real-time mobility tracking platform. "
        "WebSocket primary, REST polling fallback."
    ),
    lifespan=lifespan,
)

app.add_middleware(AuthRateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=settings.CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

app.include_router(auth_router)
app.include_router(driver_router)
app.include_router(ws_router)
app.include_router(superadmin_router)
app.include_router(admin_router)
app.include_router(parent_router)
app.include_router(vehicle_owner_router)


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

@app.get("/health", tags=["Meta"], summary="Service health check")
async def health():
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }
