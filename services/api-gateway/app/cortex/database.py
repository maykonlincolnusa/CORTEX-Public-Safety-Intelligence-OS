from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import UUID

import asyncpg

from cortex.events import EventEnvelope, VisionDetection


class Database:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self.pool = pool

    @classmethod
    async def connect(cls, url: str) -> "Database":
        return cls(await asyncpg.create_pool(url, min_size=1, max_size=8, command_timeout=10))

    async def close(self) -> None:
        await self.pool.close()

    async def ping(self) -> bool:
        try:
            async with self.pool.acquire() as connection:
                await connection.execute("SELECT 1")
            return True
        except asyncpg.PostgresError:
            return False

    async def bootstrap_operator(self, password_salt: str, password_hash: str) -> None:
        await self.pool.execute(
            """
            INSERT INTO users (user_id, organization_id, username, role, password_salt, password_hash)
            VALUES ('00000000-0000-0000-0000-000000000002',
                    '00000000-0000-0000-0000-000000000001',
                    'operator', 'OPERATOR', $1, $2)
            ON CONFLICT (organization_id, username) DO NOTHING
            """,
            password_salt,
            password_hash,
        )

    async def find_user(self, username: str) -> asyncpg.Record | None:
        return await self.pool.fetchrow(
            """
            SELECT user_id, organization_id, username, role, password_salt, password_hash
            FROM users
            WHERE username = $1
            """,
            username,
        )

    async def find_user_by_id(self, user_id: UUID) -> asyncpg.Record | None:
        return await self.pool.fetchrow(
            """
            SELECT user_id, organization_id, username, role, password_salt, password_hash
            FROM users
            WHERE user_id = $1
            """,
            user_id,
        )

    async def store_refresh_token(self, token_id: UUID, user_id: UUID, expires_at: datetime) -> None:
        await self.pool.execute(
            "INSERT INTO refresh_tokens (token_id, user_id, expires_at) VALUES ($1, $2, $3)",
            token_id,
            user_id,
            expires_at,
        )

    async def valid_refresh_token(self, token_id: UUID, user_id: UUID) -> bool:
        record = await self.pool.fetchrow(
            """
            SELECT token_id FROM refresh_tokens
            WHERE token_id = $1 AND user_id = $2 AND revoked_at IS NULL AND expires_at > now()
            """,
            token_id,
            user_id,
        )
        return record is not None

    async def record_event(self, connection: asyncpg.Connection, event: EventEnvelope) -> None:
        await connection.execute(
            """
            INSERT INTO event_log (
                event_id, event_type, schema_version, source, event_time, ingestion_time,
                correlation_id, trace_id, payload
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb)
            ON CONFLICT (event_id) DO NOTHING
            """,
            event.event_id,
            event.event_type,
            event.schema_version,
            event.source,
            event.event_time,
            event.ingestion_time,
            event.correlation_id,
            event.trace_id,
            json.dumps(event.payload),
        )

    async def process_detection(self, event: EventEnvelope, detection: VisionDetection) -> dict[str, Any] | None:
        """Returns a track only when this event was not previously derived."""
        async with self.pool.acquire() as connection:
            async with connection.transaction():
                inserted = await connection.fetchval(
                    """
                    INSERT INTO processed_events (event_id, consumer_name)
                    VALUES ($1, 'tracking-service')
                    ON CONFLICT (event_id, consumer_name) DO NOTHING
                    RETURNING event_id
                    """,
                    event.event_id,
                )
                if inserted is None:
                    return None

                await self.record_event(connection, event)
                existing = await connection.fetchrow(
                    "SELECT track_id FROM tracks WHERE track_id = $1 FOR UPDATE", detection.track_candidate
                )
                if existing is None:
                    await connection.execute(
                        """
                        INSERT INTO tracks (
                            track_id, object_type, first_seen, last_seen, position, velocity_mps,
                            direction_degrees, observations, source_sensors, confidence
                        ) VALUES (
                            $1, $2, $3, $3, ST_SetSRID(ST_MakePoint($4, $5), 4326), $6, $7, 1, ARRAY[$8], $9
                        )
                        """,
                        detection.track_candidate,
                        detection.object_class,
                        event.event_time,
                        detection.longitude,
                        detection.latitude,
                        detection.velocity_mps,
                        detection.direction_degrees,
                        detection.camera_id,
                        detection.confidence,
                    )
                    created = True
                else:
                    await connection.execute(
                        """
                        UPDATE tracks
                        SET last_seen = $2,
                            position = ST_SetSRID(ST_MakePoint($3, $4), 4326),
                            velocity_mps = $5,
                            direction_degrees = $6,
                            observations = observations + 1,
                            source_sensors = CASE
                                WHEN $7 = ANY(source_sensors) THEN source_sensors
                                ELSE array_append(source_sensors, $7)
                            END,
                            confidence = $8,
                            updated_at = now()
                        WHERE track_id = $1
                        """,
                        detection.track_candidate,
                        event.event_time,
                        detection.longitude,
                        detection.latitude,
                        detection.velocity_mps,
                        detection.direction_degrees,
                        detection.camera_id,
                        detection.confidence,
                    )
                    created = False

                await connection.execute(
                    """
                    INSERT INTO track_observations (
                        event_id, track_id, camera_id, observed_at, position, confidence
                    ) VALUES ($1, $2, $3, $4, ST_SetSRID(ST_MakePoint($5, $6), 4326), $7)
                    """,
                    event.event_id,
                    detection.track_candidate,
                    detection.camera_id,
                    event.event_time,
                    detection.longitude,
                    detection.latitude,
                    detection.confidence,
                )

                row = await connection.fetchrow(
                    """
                    SELECT track_id, object_type, first_seen, last_seen,
                           ST_X(position)::float AS longitude, ST_Y(position)::float AS latitude,
                           velocity_mps, direction_degrees, observations, source_sensors, confidence
                    FROM tracks WHERE track_id = $1
                    """,
                    detection.track_candidate,
                )
        return {**dict(row), "created": created}

    async def list_tracks(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = await self.pool.fetch(
            """
            SELECT track_id, object_type, first_seen, last_seen,
                   ST_X(position)::float AS longitude, ST_Y(position)::float AS latitude,
                   velocity_mps, direction_degrees, observations, source_sensors, confidence
            FROM tracks
            ORDER BY last_seen DESC
            LIMIT $1
            """,
            limit,
        )
        return [dict(row) for row in rows]

    async def list_events(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = await self.pool.fetch(
            """
            SELECT event_id, event_type, source, event_time, correlation_id, trace_id, payload
            FROM event_log ORDER BY event_time DESC LIMIT $1
            """,
            limit,
        )
        return [dict(row) for row in rows]

    async def list_sensors(self) -> list[dict[str, Any]]:
        rows = await self.pool.fetch(
            """
            SELECT sensor_id, sensor_type, name, status,
                   ST_X(position)::float AS longitude, ST_Y(position)::float AS latitude
            FROM sensors ORDER BY sensor_id
            """
        )
        return [dict(row) for row in rows]

    async def correlate_track_event(
        self, event: EventEnvelope, radius_meters: float, window_seconds: int
    ) -> dict[str, Any] | None:
        """Derive an operational incident from a time-bounded person/vehicle proximity relation."""
        track = event.payload.get("track")
        if not isinstance(track, dict):
            raise ValueError("tracking event payload must include a track")
        track_id = str(track["track_id"])
        object_type = str(track["object_type"])
        if object_type not in {"PERSON", "VEHICLE"}:
            return None
        counterpart_type = "VEHICLE" if object_type == "PERSON" else "PERSON"
        longitude = float(track["longitude"])
        latitude = float(track["latitude"])
        confidence = float(track["confidence"])
        async with self.pool.acquire() as connection:
            async with connection.transaction():
                claimed = await connection.fetchval(
                    """
                    INSERT INTO processed_events (event_id, consumer_name)
                    VALUES ($1, 'event-correlation')
                    ON CONFLICT (event_id, consumer_name) DO NOTHING
                    RETURNING event_id
                    """,
                    event.event_id,
                )
                if claimed is None:
                    return None
                await self.record_event(connection, event)
                related = await connection.fetchrow(
                    """
                    SELECT track_id, object_type, confidence
                    FROM tracks
                    WHERE track_id <> $1
                      AND object_type = $2
                      AND last_seen >= $3 - ($4 * interval '1 second')
                      AND ST_DWithin(
                          position::geography,
                          ST_SetSRID(ST_MakePoint($5, $6), 4326)::geography,
                          $7
                      )
                    ORDER BY last_seen DESC
                    LIMIT 1
                    """,
                    track_id,
                    counterpart_type,
                    event.event_time,
                    window_seconds,
                    longitude,
                    latitude,
                    radius_meters,
                )
                if related is None:
                    return None
                incident_tracks = sorted([track_id, related["track_id"]])
                incident = await connection.fetchrow(
                    """
                    SELECT incident_id, status, severity, created_at, updated_at, tracks, event_count, confidence, reason
                    FROM incidents
                    WHERE status = 'OPEN' AND tracks @> $1::text[]
                    ORDER BY updated_at DESC
                    LIMIT 1
                    FOR UPDATE
                    """,
                    incident_tracks,
                )
                reason = {
                    "rule": "person_vehicle_spatiotemporal_proximity",
                    "radius_meters": radius_meters,
                    "window_seconds": window_seconds,
                }
                incident_confidence = round(min(confidence, float(related["confidence"])), 4)
                created = incident is None
                if incident is None:
                    incident = await connection.fetchrow(
                        """
                        INSERT INTO incidents (status, severity, tracks, confidence, reason)
                        VALUES ('OPEN', 'MEDIUM', $1::text[], $2, $3::jsonb)
                        RETURNING incident_id, status, severity, created_at, updated_at, tracks, event_count, confidence, reason
                        """,
                        incident_tracks,
                        incident_confidence,
                        json.dumps(reason),
                    )
                else:
                    incident = await connection.fetchrow(
                        """
                        UPDATE incidents
                        SET event_count = event_count + 1,
                            updated_at = now(),
                            confidence = GREATEST(confidence, $2)
                        WHERE incident_id = $1
                        RETURNING incident_id, status, severity, created_at, updated_at, tracks, event_count, confidence, reason
                        """,
                        incident["incident_id"],
                        incident_confidence,
                    )
                await connection.execute(
                    "INSERT INTO incident_events (incident_id, event_id) VALUES ($1, $2)",
                    incident["incident_id"],
                    event.event_id,
                )
        return {**dict(incident), "created": created}

    async def list_incidents(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = await self.pool.fetch(
            """
            SELECT incident_id, status, severity, created_at, updated_at, tracks, event_count, confidence, reason
            FROM incidents
            ORDER BY updated_at DESC
            LIMIT $1
            """,
            limit,
        )
        return [dict(row) for row in rows]
