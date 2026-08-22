from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime
from typing import Any

import clickhouse_connect
from clickhouse_connect.driver.exceptions import DatabaseError

from cortex.events import EventEnvelope
from cortex.settings import Settings


def make_clickhouse_client(settings: Settings, database: str | None = None):
    return clickhouse_connect.get_client(
        host=settings.clickhouse_host,
        port=settings.clickhouse_port,
        username=settings.clickhouse_user,
        password=settings.clickhouse_password,
        database=database or settings.clickhouse_database,
        secure=settings.clickhouse_secure,
    )


class AnalyticsStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def initialize(self) -> None:
        database = self.settings.clickhouse_database
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", database):
            raise ValueError("ClickHouse database name must be a simple identifier")
        try:
            client = make_clickhouse_client(self.settings)
        except DatabaseError as error:
            if "unknown database" not in str(error).lower() and "doesn't exist" not in str(error).lower():
                raise
            bootstrap_client = make_clickhouse_client(self.settings, database="default")
            bootstrap_client.command(f"CREATE DATABASE IF NOT EXISTS {database}")
            client = make_clickhouse_client(self.settings)
        client.command(
            """
            CREATE TABLE IF NOT EXISTS events (
                event_id UUID,
                event_type LowCardinality(String),
                schema_version LowCardinality(String),
                source LowCardinality(String),
                event_time DateTime64(3, 'UTC'),
                ingestion_time DateTime64(3, 'UTC'),
                correlation_id UUID,
                trace_id UUID,
                payload String
            ) ENGINE = ReplacingMergeTree(ingestion_time)
            ORDER BY event_id
            """
        )

    def write_events(self, events: list[EventEnvelope]) -> None:
        if not events:
            return
        client = make_clickhouse_client(self.settings)
        rows = [
            [
                str(event.event_id),
                event.event_type,
                event.schema_version,
                event.source,
                event.event_time,
                event.ingestion_time,
                str(event.correlation_id),
                str(event.trace_id),
                event.model_dump_json(),
            ]
            for event in events
        ]
        client.insert(
            "events",
            rows,
            column_names=[
                "event_id",
                "event_type",
                "schema_version",
                "source",
                "event_time",
                "ingestion_time",
                "correlation_id",
                "trace_id",
                "payload",
            ],
        )

    async def overview(self) -> dict[str, Any]:
        return await asyncio.to_thread(self._overview)

    def _overview(self) -> dict[str, Any]:
        client = make_clickhouse_client(self.settings)
        events_24h = client.query(
            "SELECT count() FROM events FINAL WHERE event_time >= now() - INTERVAL 24 HOUR"
        ).result_rows[0][0]
        detections_24h = client.query(
            "SELECT count() FROM events FINAL WHERE event_type = 'vision.detection' AND event_time >= now() - INTERVAL 24 HOUR"
        ).result_rows[0][0]
        incidents_24h = client.query(
            "SELECT count() FROM events FINAL WHERE event_type = 'incident.created' AND event_time >= now() - INTERVAL 24 HOUR"
        ).result_rows[0][0]
        trend = client.query(
            """
            SELECT toStartOfHour(event_time) AS hour, count() AS events
            FROM events FINAL
            WHERE event_time >= now() - INTERVAL 24 HOUR
            GROUP BY hour
            ORDER BY hour
            """
        ).result_rows
        by_type = client.query(
            """
            SELECT event_type, count() AS events
            FROM events FINAL
            WHERE event_time >= now() - INTERVAL 24 HOUR
            GROUP BY event_type
            ORDER BY events DESC
            LIMIT 8
            """
        ).result_rows
        return {
            "available": True,
            "generated_at": datetime.now(UTC).isoformat(),
            "events_24h": events_24h,
            "detections_24h": detections_24h,
            "incidents_24h": incidents_24h,
            "trend": [{"hour": hour.isoformat(), "events": events} for hour, events in trend],
            "by_type": [{"event_type": event_type, "events": events} for event_type, events in by_type],
        }
