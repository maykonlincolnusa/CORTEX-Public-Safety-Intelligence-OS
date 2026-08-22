from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import WebSocket
from redis.asyncio import Redis

logger = logging.getLogger(__name__)


class OperationalHub:
    def __init__(self) -> None:
        self.connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.connections.discard(websocket)

    async def broadcast(self, message: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        for websocket in self.connections:
            try:
                await websocket.send_json(message)
            except Exception:
                stale.append(websocket)
        for websocket in stale:
            self.disconnect(websocket)


async def relay_redis_messages(redis: Redis, hub: OperationalHub) -> None:
    pubsub = redis.pubsub()
    await pubsub.subscribe("cortex:realtime")
    try:
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message and message["type"] == "message":
                raw = message["data"]
                decoded = raw.decode("utf-8") if isinstance(raw, bytes) else raw
                await hub.broadcast(json.loads(decoded))
            await asyncio.sleep(0.05)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Redis real-time relay stopped unexpectedly")
        raise
    finally:
        await pubsub.unsubscribe("cortex:realtime")
        await pubsub.aclose()
