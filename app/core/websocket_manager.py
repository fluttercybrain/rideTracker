"""
WebSocket connection manager with Redis pub/sub relay.

Architecture:
  - One Redis pub/sub subscription per vehicle (regardless of viewer count).
  - Each subscription runs as an asyncio Task.
  - When the last viewer for a vehicle disconnects, the task is cancelled and
    the Redis channel is unsubscribed automatically.
"""
import asyncio
import json
import logging
from collections import defaultdict

import redis.asyncio as aioredis
from fastapi import WebSocket

from app.core.redis_client import get_redis

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self) -> None:
        # vehicleId  →  set of active WebSocket connections
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        # vehicleId  →  running asyncio Task that relays Redis → WS
        self._relay_tasks: dict[str, asyncio.Task] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def connect(self, websocket: WebSocket, vehicle_id: str) -> None:
        await websocket.accept()
        self._connections[vehicle_id].add(websocket)
        logger.info(
            "[WS] +1 viewer for %s  (total=%d)",
            vehicle_id,
            len(self._connections[vehicle_id]),
        )
        self._ensure_relay(vehicle_id)

    async def disconnect(self, websocket: WebSocket, vehicle_id: str) -> None:
        self._connections[vehicle_id].discard(websocket)
        count = len(self._connections[vehicle_id])
        logger.info("[WS] -1 viewer for %s  (remaining=%d)", vehicle_id, count)
        if count == 0:
            self._cancel_relay(vehicle_id)
            del self._connections[vehicle_id]

    async def broadcast(self, vehicle_id: str, message: dict) -> None:
        """Push a JSON message to every viewer of *vehicle_id*."""
        if vehicle_id not in self._connections:
            return
        payload = json.dumps(message)
        dead: set[WebSocket] = set()
        for ws in set(self._connections[vehicle_id]):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.add(ws)
        self._connections[vehicle_id] -= dead

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _ensure_relay(self, vehicle_id: str) -> None:
        task = self._relay_tasks.get(vehicle_id)
        if task is None or task.done():
            self._relay_tasks[vehicle_id] = asyncio.create_task(
                self._redis_relay(vehicle_id),
                name=f"relay:{vehicle_id}",
            )

    def _cancel_relay(self, vehicle_id: str) -> None:
        task = self._relay_tasks.pop(vehicle_id, None)
        if task and not task.done():
            task.cancel()

    async def _redis_relay(self, vehicle_id: str) -> None:
        """Subscribe to Redis and forward every message to WebSocket viewers."""
        channel = f"vehicle_updates:{vehicle_id}"
        redis: aioredis.Redis = await get_redis()
        pubsub = redis.pubsub()
        try:
            await pubsub.subscribe(channel)
            logger.info("[PubSub] Subscribed → %s", channel)
            async for msg in pubsub.listen():
                if msg["type"] != "message":
                    continue
                data = json.loads(msg["data"])
                await self.broadcast(vehicle_id, data)
                if not self._connections.get(vehicle_id):
                    break  # all viewers gone
        except asyncio.CancelledError:
            logger.info("[PubSub] Unsubscribing ← %s", channel)
        except Exception as exc:
            logger.error("[PubSub] Error on %s: %s", channel, exc)
        finally:
            try:
                await pubsub.unsubscribe(channel)
                await pubsub.aclose()
            except Exception:
                pass


# Module-level singleton
ws_manager = ConnectionManager()
