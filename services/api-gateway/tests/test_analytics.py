import asyncio
import io
from datetime import UTC, datetime

import pyarrow.parquet as pq
import pytest
from clickhouse_connect.driver.exceptions import DatabaseError

from cortex import main as api_main
from cortex.analytics_store import AnalyticsStore
from cortex.analytics_worker import (
    DLQ_TOPIC,
    AnalyticsRecord,
    ensure_lake_bucket,
    persist_batch,
    write_parquet_batch,
)
from cortex.events import EventEnvelope
from cortex.settings import Settings


class QueryResult:
    def __init__(self, rows):
        self.result_rows = rows


class AnalyticsClient:
    def __init__(self) -> None:
        self.commands: list[str] = []
        self.inserted_rows: list[list[object]] = []

    def command(self, statement: str) -> None:
        self.commands.append(statement)

    def insert(self, _: str, rows: list[list[object]], **__: object) -> None:
        self.inserted_rows.extend(rows)

    def query(self, statement: str) -> QueryResult:
        if "event_type = 'vision.detection'" in statement:
            return QueryResult([[7]])
        if "event_type = 'incident.created'" in statement:
            return QueryResult([[2]])
        if "toStartOfHour" in statement:
            return QueryResult([[datetime(2026, 8, 22, 9, tzinfo=UTC), 5]])
        if "GROUP BY event_type" in statement:
            return QueryResult([["vision.detection", 7]])
        return QueryResult([[12]])


class ObjectStore:
    def __init__(self) -> None:
        self.created_buckets: list[str] = []
        self.objects: dict[str, bytes] = {}

    def bucket_exists(self, _: str) -> bool:
        return bool(self.created_buckets)

    def make_bucket(self, bucket: str) -> None:
        self.created_buckets.append(bucket)

    def put_object(self, _: str, object_name: str, data: io.BytesIO, *__: object) -> None:
        self.objects[object_name] = data.read()


class SourceRecord:
    def __init__(self, value: bytes, topic: str = "vision.detection", partition: int = 0, offset: int = 8) -> None:
        self.value = value
        self.topic = topic
        self.partition = partition
        self.offset = offset


class BatchConsumer:
    def __init__(self) -> None:
        self.commit_count = 0

    async def commit(self) -> None:
        self.commit_count += 1


class BatchProducer:
    def __init__(self) -> None:
        self.messages: list[tuple[str, bytes, bytes]] = []

    async def send_and_wait(self, topic: str, value: bytes, key: bytes) -> None:
        self.messages.append((topic, value, key))


class BatchStore:
    def __init__(self, calls: list[str]) -> None:
        self.calls = calls

    def write_events(self, _: list[EventEnvelope]) -> None:
        self.calls.append("clickhouse")


def event_at(event_type: str, at: datetime) -> EventEnvelope:
    return EventEnvelope(
        event_type=event_type,
        source="test-service",
        event_time=at,
        payload={"camera_id": "CAM-001"},
    )


def test_analytics_store_writes_versioned_events_and_returns_console_contract(monkeypatch) -> None:
    client = AnalyticsClient()
    monkeypatch.setattr("cortex.analytics_store.make_clickhouse_client", lambda *_args, **_kwargs: client)
    store = AnalyticsStore(Settings())
    event = event_at("vision.detection", datetime(2026, 8, 22, 9, tzinfo=UTC))

    store.initialize()
    store.write_events([event])
    overview = asyncio.run(store.overview())

    assert "schema_version" in client.commands[0]
    assert client.inserted_rows[0][2] == "1.0"
    assert overview == {
        "available": True,
        "generated_at": overview["generated_at"],
        "events_24h": 12,
        "detections_24h": 7,
        "incidents_24h": 2,
        "trend": [{"hour": "2026-08-22T09:00:00+00:00", "events": 5}],
        "by_type": [{"event_type": "vision.detection", "events": 7}],
    }


def test_analytics_store_bootstraps_only_a_missing_database(monkeypatch) -> None:
    bootstrap_client = AnalyticsClient()
    storage_client = AnalyticsClient()
    calls: list[str | None] = []

    def client_factory(_settings, database=None):
        calls.append(database)
        if database == "default":
            return bootstrap_client
        if calls.count(None) == 1:
            raise DatabaseError("Code: 81. DB::Exception: Unknown database cortex")
        return storage_client

    monkeypatch.setattr("cortex.analytics_store.make_clickhouse_client", client_factory)

    AnalyticsStore(Settings()).initialize()

    assert calls == [None, "default", None]
    assert bootstrap_client.commands == ["CREATE DATABASE IF NOT EXISTS cortex"]
    assert "CREATE TABLE" in storage_client.commands[0]


def test_bronze_storage_partitions_events_and_uses_repeatable_object_names(monkeypatch) -> None:
    object_store = ObjectStore()
    monkeypatch.setattr("cortex.analytics_worker.make_minio_client", lambda _settings: object_store)
    records = [
        AnalyticsRecord(event_at("sensor.raw", datetime(2026, 8, 21, 23, 59, tzinfo=UTC)), "sensor.raw", 0, 17),
        AnalyticsRecord(event_at("vision.detection", datetime(2026, 8, 22, 0, 1, tzinfo=UTC)), "vision.detection", 0, 18),
    ]

    ensure_lake_bucket(Settings())
    object_names = write_parquet_batch(Settings(), records)
    repeated_object_names = write_parquet_batch(Settings(), records)

    assert object_names == repeated_object_names
    assert object_store.created_buckets == ["cortex-lake"]
    assert {"event_date=2026-08-21", "event_date=2026-08-22"} == {
        next(part for part in name.split("/") if part.startswith("event_date=")) for name in object_names
    }
    records = [pq.read_table(io.BytesIO(payload)).to_pylist() for payload in object_store.objects.values()]
    assert {record[0]["schema_version"] for record in records} == {"1.0"}


def test_batch_commits_only_after_clickhouse_and_lakehouse_writes(monkeypatch) -> None:
    calls: list[str] = []
    consumer = BatchConsumer()
    producer = BatchProducer()
    event = event_at("vision.detection", datetime(2026, 8, 22, 9, tzinfo=UTC))

    def write_lakehouse(*_args) -> list[str]:
        calls.append("lakehouse")
        return ["bronze/events/event_date=2026-08-22/batch-test.parquet"]

    monkeypatch.setattr("cortex.analytics_worker.write_parquet_batch", write_lakehouse)
    processed, lake_objects = asyncio.run(
        persist_batch(
            Settings(),
            consumer,
            producer,
            BatchStore(calls),
            {"vision.detection-0": [SourceRecord(event.model_dump_json().encode("utf-8"))]},
        )
    )

    assert processed == 1
    assert lake_objects == ["bronze/events/event_date=2026-08-22/batch-test.parquet"]
    assert calls == ["clickhouse", "lakehouse"]
    assert consumer.commit_count == 1


def test_batch_does_not_commit_when_lakehouse_write_fails(monkeypatch) -> None:
    calls: list[str] = []
    consumer = BatchConsumer()
    producer = BatchProducer()
    event = event_at("vision.detection", datetime(2026, 8, 22, 9, tzinfo=UTC))

    def fail_lakehouse(*_args) -> list[str]:
        calls.append("lakehouse")
        raise OSError("MinIO unavailable")

    monkeypatch.setattr("cortex.analytics_worker.write_parquet_batch", fail_lakehouse)

    with pytest.raises(OSError, match="MinIO unavailable"):
        asyncio.run(
            persist_batch(
                Settings(),
                consumer,
                producer,
                BatchStore(calls),
                {"vision.detection-0": [SourceRecord(event.model_dump_json().encode("utf-8"))]},
            )
        )

    assert calls == ["clickhouse", "lakehouse"]
    assert consumer.commit_count == 0


def test_malformed_source_event_is_sanitized_to_dead_letter_before_commit() -> None:
    consumer = BatchConsumer()
    producer = BatchProducer()
    source = SourceRecord(b"{not-valid-json", topic="sensor.raw", partition=3, offset=91)

    processed, lake_objects = asyncio.run(
        persist_batch(Settings(), consumer, producer, BatchStore([]), {"sensor.raw-3": [source]})
    )

    assert processed == 0
    assert lake_objects == []
    assert consumer.commit_count == 1
    assert producer.messages[0][0] == DLQ_TOPIC
    quarantine_event = EventEnvelope.model_validate_json(producer.messages[0][1])
    assert quarantine_event.payload["offset"] == 91
    assert quarantine_event.payload["message_sha256"]
    assert "raw_payload" not in quarantine_event.payload


def test_analytics_endpoint_degrades_without_analytics_dependencies(monkeypatch) -> None:
    class UnavailableStore:
        async def overview(self):
            raise RuntimeError("ClickHouse unavailable")

    monkeypatch.setattr(api_main, "AnalyticsStore", lambda _settings: UnavailableStore())

    result = asyncio.run(api_main.analytics_overview({}, Settings()))

    assert result["available"] is False
    assert result["events_24h"] == 0
    assert result["trend"] == []


def test_analytics_endpoint_has_an_openapi_response_contract() -> None:
    operation = api_main.app.openapi()["paths"]["/api/v1/analytics/overview"]["get"]

    assert operation["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/AnalyticsOverview"
    }
    assert operation["security"] == [{"HTTPBearer": []}]
