from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from redis.asyncio import Redis

from cortex.analytics_store import AnalyticsStore
from cortex.database import Database
from cortex.logging import configure_logging
from cortex.realtime import OperationalHub, relay_redis_messages
from cortex.security import (
    decode_token,
    encode_token,
    hash_password,
    new_refresh_token_id,
    require_operator,
    verify_password,
)
from cortex.settings import Settings, get_settings

logger = logging.getLogger(__name__)


class TokenRequest(BaseModel):
    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=12, max_length=256)


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class SimulatorStatus(BaseModel):
    enabled: bool


class AnalyticsTrendPoint(BaseModel):
    hour: datetime
    events: int = Field(ge=0)


class AnalyticsTypeBreakdown(BaseModel):
    event_type: str
    events: int = Field(ge=0)


class AnalyticsOverview(BaseModel):
    available: bool
    generated_at: datetime
    events_24h: int = Field(ge=0)
    detections_24h: int = Field(ge=0)
    incidents_24h: int = Field(ge=0)
    trend: list[AnalyticsTrendPoint]
    by_type: list[AnalyticsTypeBreakdown]


def serialize_record(record: dict[str, Any]) -> dict[str, Any]:
    """FastAPI can encode these too; this keeps Redis state portable between services."""
    result: dict[str, Any] = {}
    for key, value in record.items():
        if isinstance(value, (datetime, UUID)):
            result[key] = value.isoformat()
        else:
            result[key] = value
    return result


async def issue_tokens(database: Database, user: dict[str, Any], settings: Settings) -> TokenResponse:
    access_lifetime = timedelta(minutes=15)
    refresh_lifetime = timedelta(days=7)
    refresh_token_id = new_refresh_token_id()
    refresh_expiration = datetime.now(UTC) + refresh_lifetime
    claims = {
        "sub": str(user["user_id"]),
        "organization_id": str(user["organization_id"]),
        "role": user["role"],
    }
    access_token = encode_token({**claims, "type": "access"}, settings, access_lifetime)
    refresh_token = encode_token(
        {**claims, "type": "refresh", "jti": str(refresh_token_id)}, settings, refresh_lifetime
    )
    await database.store_refresh_token(refresh_token_id, user["user_id"], refresh_expiration)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=int(access_lifetime.total_seconds()),
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    database = await Database.connect(settings.database_url)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    await redis.ping()

    salt, password_hash = hash_password(settings.bootstrap_operator_password)
    await database.bootstrap_operator(salt, password_hash)
    await redis.setnx("simulation:enabled", "true" if settings.demo_mode else "false")

    hub = OperationalHub()
    relay_task = asyncio.create_task(relay_redis_messages(redis, hub), name="redis-realtime-relay")
    app.state.database = database
    app.state.redis = redis
    app.state.hub = hub
    try:
        yield
    finally:
        relay_task.cancel()
        try:
            await relay_task
        except asyncio.CancelledError:
            pass
        await redis.aclose()
        await database.close()


app = FastAPI(
    title="CORTEX API Gateway",
    version="0.1.0",
    summary="Operational intelligence API for the CORTEX first vertical slice.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)


def get_database(request: Request) -> Database:
    return request.app.state.database  # type: ignore[no-any-return]


def get_redis(request: Request) -> Redis:
    return request.app.state.redis  # type: ignore[no-any-return]


DatabaseDependency = Annotated[Database, Depends(get_database)]
RedisDependency = Annotated[Redis, Depends(get_redis)]
OperatorDependency = Annotated[dict[str, Any], Depends(require_operator)]


@app.get("/healthz", tags=["system"])
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz", tags=["system"])
async def readyz(database: DatabaseDependency, redis: RedisDependency) -> dict[str, str]:
    database_ready = await database.ping()
    try:
        redis_ready = bool(await redis.ping())
    except Exception:
        redis_ready = False
    if not database_ready or not redis_ready:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Dependencies unavailable")
    return {"status": "ready"}


@app.post("/api/v1/auth/token", response_model=TokenResponse, tags=["auth"])
async def create_token(
    credentials: TokenRequest, database: DatabaseDependency, settings: Settings = Depends(get_settings)
) -> TokenResponse:
    user = await database.find_user(credentials.username)
    if user is None or not verify_password(
        credentials.password, user["password_salt"], user["password_hash"]
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    return await issue_tokens(database, dict(user), settings)


@app.post("/api/v1/auth/refresh", response_model=TokenResponse, tags=["auth"])
async def refresh_token(
    request: RefreshRequest, database: DatabaseDependency, settings: Settings = Depends(get_settings)
) -> TokenResponse:
    claims = decode_token(request.refresh_token, settings)
    if claims.get("type") != "refresh" or "jti" not in claims:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token required")
    user_id = UUID(claims["sub"])
    if not await database.valid_refresh_token(UUID(claims["jti"]), user_id):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token revoked or expired")
    user = await database.find_user_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User no longer exists")
    return await issue_tokens(database, dict(user), settings)


@app.get("/api/v1/tracks", tags=["tracks"])
async def tracks(_: OperatorDependency, database: DatabaseDependency, limit: int = 100) -> list[dict[str, Any]]:
    return [serialize_record(track) for track in await database.list_tracks(min(max(limit, 1), 500))]


@app.get("/api/v1/geo/tracks", tags=["geospatial"])
async def geo_tracks(_: OperatorDependency, database: DatabaseDependency, limit: int = 100) -> list[dict[str, Any]]:
    return [serialize_record(track) for track in await database.list_tracks(min(max(limit, 1), 500))]


@app.get("/api/v1/events", tags=["events"])
async def events(_: OperatorDependency, database: DatabaseDependency, limit: int = 50) -> list[dict[str, Any]]:
    return [serialize_record(event) for event in await database.list_events(min(max(limit, 1), 200))]


@app.get("/api/v1/sensors", tags=["sensors"])
async def sensors(_: OperatorDependency, database: DatabaseDependency) -> list[dict[str, Any]]:
    return [serialize_record(sensor) for sensor in await database.list_sensors()]


@app.get("/api/v1/incidents", tags=["incidents"])
async def incidents(_: OperatorDependency, database: DatabaseDependency, limit: int = 100) -> list[dict[str, Any]]:
    return [serialize_record(incident) for incident in await database.list_incidents(min(max(limit, 1), 500))]


@app.get("/api/v1/analytics/overview", response_model=AnalyticsOverview, tags=["analytics"])
async def analytics_overview(_: OperatorDependency, settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    try:
        return await AnalyticsStore(settings).overview()
    except Exception:
        logger.exception("analytics overview is unavailable")
        return {
            "available": False,
            "generated_at": datetime.now(UTC).isoformat(),
            "events_24h": 0,
            "detections_24h": 0,
            "incidents_24h": 0,
            "trend": [],
            "by_type": [],
        }


@app.get("/api/v1/operational-state", tags=["operational"])
async def operational_state(
    _: OperatorDependency, database: DatabaseDependency, redis: RedisDependency
) -> dict[str, Any]:
    enabled = await redis.get("simulation:enabled")
    tracks_state = await database.list_tracks(100)
    incidents_state = await database.list_incidents(100)
    return {
        "active_tracks": [serialize_record(track) for track in tracks_state],
        "active_incidents": [serialize_record(incident) for incident in incidents_state],
        "simulation": {"enabled": enabled == "true"},
        "system_health": {"api": "healthy", "redis": "healthy", "database": "healthy"},
    }


@app.post("/api/v1/simulation/start", response_model=SimulatorStatus, tags=["simulation"])
async def start_simulation(_: OperatorDependency, redis: RedisDependency) -> SimulatorStatus:
    await redis.set("simulation:enabled", "true")
    await redis.publish("cortex:realtime", '{"type":"simulation.status","data":{"enabled":true}}')
    return SimulatorStatus(enabled=True)


@app.post("/api/v1/simulation/stop", response_model=SimulatorStatus, tags=["simulation"])
async def stop_simulation(_: OperatorDependency, redis: RedisDependency) -> SimulatorStatus:
    await redis.set("simulation:enabled", "false")
    await redis.publish("cortex:realtime", '{"type":"simulation.status","data":{"enabled":false}}')
    return SimulatorStatus(enabled=False)


@app.websocket("/api/v1/ws/operational")
async def operational_websocket(websocket: WebSocket) -> None:
    settings = get_settings()
    token = websocket.query_params.get("access_token")
    if not settings.demo_mode:
        if token is None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        try:
            claims = decode_token(token, settings)
            if claims.get("type") != "access":
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                return
        except HTTPException:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

    hub: OperationalHub = websocket.app.state.hub
    redis: Redis = websocket.app.state.redis
    await hub.connect(websocket)
    try:
        enabled = await redis.get("simulation:enabled")
        await websocket.send_json(
            {"type": "system.health", "data": {"api": "healthy", "simulation_enabled": enabled == "true"}}
        )
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        hub.disconnect(websocket)
