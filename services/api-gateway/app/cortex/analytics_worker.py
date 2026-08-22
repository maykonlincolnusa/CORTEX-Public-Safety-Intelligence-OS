from __future__ import annotations

import asyncio
import hashlib
import io
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC
from typing import TYPE_CHECKING

import pyarrow as pa
import pyarrow.parquet as pq
from aiokafka import AIOKafkaConsumer
from aiokafka import AIOKafkaProducer
from minio import Minio
from minio.error import S3Error

from cortex.analytics_store import AnalyticsStore
from cortex.events import EventEnvelope, new_event
from cortex.logging import configure_logging
from cortex.settings import get_settings

logger = logging.getLogger(__name__)
TOPICS = (
    "sensor.raw",
    "vision.detection",
    "vision.face_detected",
    "tracking.created",
    "tracking.updated",
    "incident.created",
    "incident.updated",
)
DLQ_TOPIC = "analytics.dlq"

if TYPE_CHECKING:
    from cortex.settings import Settings


@dataclass(frozen=True)
class AnalyticsRecord:
    event: EventEnvelope
    kafka_topic: str
    kafka_partition: int
    kafka_offset: int


def make_minio_client(settings: Settings) -> Minio:
    return Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
    )


def ensure_lake_bucket(settings: Settings) -> None:
    client = make_minio_client(settings)
    try:
        if not client.bucket_exists(settings.minio_bucket):
            client.make_bucket(settings.minio_bucket)
    except S3Error as error:
        if error.code not in {"BucketAlreadyExists", "BucketAlreadyOwnedByYou"}:
            raise


def write_parquet_batch(settings: Settings, records: list[AnalyticsRecord]) -> list[str]:
    partitions: dict[str, list[AnalyticsRecord]] = defaultdict(list)
    for record in records:
        partitions[record.event.event_time.astimezone(UTC).strftime("%Y-%m-%d")].append(record)

    object_names: list[str] = []
    client = make_minio_client(settings)
    for partition, partition_records in partitions.items():
        records = [
            {
                "event_id": str(record.event.event_id),
                "event_type": record.event.event_type,
                "schema_version": record.event.schema_version,
                "source": record.event.source,
                "event_time": record.event.event_time,
                "ingestion_time": record.event.ingestion_time,
                "correlation_id": str(record.event.correlation_id),
                "trace_id": str(record.event.trace_id),
                "kafka_topic": record.kafka_topic,
                "kafka_partition": record.kafka_partition,
                "kafka_offset": record.kafka_offset,
                "payload": record.event.model_dump_json(),
            }
            for record in partition_records
        ]
        buffer = io.BytesIO()
        pq.write_table(pa.Table.from_pylist(records), buffer, compression="zstd")
        payload = buffer.getvalue()
        batch_id = hashlib.sha256(
            ",".join(
                sorted(f"{record.kafka_topic}:{record.kafka_partition}:{record.kafka_offset}" for record in partition_records)
            ).encode("ascii")
        ).hexdigest()[:24]
        object_name = f"bronze/events/event_date={partition}/batch-{batch_id}.parquet"
        client.put_object(
            settings.minio_bucket,
            object_name,
            io.BytesIO(payload),
            len(payload),
            "application/vnd.apache.parquet",
        )
        object_names.append(object_name)
    return object_names


async def send_to_dead_letter(producer: AIOKafkaProducer, record, error: Exception) -> None:
    message_hash = hashlib.sha256(record.value).hexdigest()
    dead_letter = new_event(
        "analytics.dead_letter",
        "analytics-worker",
        {
            "failure": type(error).__name__,
            "topic": record.topic,
            "partition": record.partition,
            "offset": record.offset,
            "message_sha256": message_hash,
        },
    )
    await producer.send_and_wait(
        DLQ_TOPIC,
        dead_letter.model_dump_json().encode("utf-8"),
        key=f"{record.topic}:{record.partition}:{record.offset}".encode("utf-8"),
    )


async def persist_batch(
    settings: Settings,
    consumer: AIOKafkaConsumer,
    producer: AIOKafkaProducer,
    store: AnalyticsStore,
    batch_records,
) -> tuple[int, list[str]]:
    analytics_records: list[AnalyticsRecord] = []
    for records in batch_records.values():
        for record in records:
            try:
                analytics_records.append(
                    AnalyticsRecord(
                        event=EventEnvelope.model_validate_json(record.value),
                        kafka_topic=record.topic,
                        kafka_partition=record.partition,
                        kafka_offset=record.offset,
                    )
                )
            except Exception as error:
                await send_to_dead_letter(producer, record, error)
                logger.warning(
                    "sent malformed source event to %s: %s:%s:%s",
                    DLQ_TOPIC,
                    record.topic,
                    record.partition,
                    record.offset,
                )
    lake_objects: list[str] = []
    if analytics_records:
        await asyncio.to_thread(store.write_events, [record.event for record in analytics_records])
        lake_objects = await asyncio.to_thread(write_parquet_batch, settings, analytics_records)
    await consumer.commit()
    return len(analytics_records), lake_objects


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    store = AnalyticsStore(settings)
    await asyncio.to_thread(store.initialize)
    await asyncio.to_thread(ensure_lake_bucket, settings)
    producer = AIOKafkaProducer(bootstrap_servers=settings.kafka_bootstrap_servers)
    consumer = AIOKafkaConsumer(
        *TOPICS,
        bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id="cortex-analytics-v1",
        enable_auto_commit=False,
        auto_offset_reset="earliest",
    )
    await producer.start()
    await consumer.start()
    logger.info("analytics-service started")
    try:
        while True:
            batch_records = await consumer.getmany(
                timeout_ms=int(settings.analytics_batch_wait_seconds * 1000),
                max_records=settings.analytics_batch_size,
            )
            if not any(batch_records.values()):
                continue
            try:
                event_count, lake_objects = await persist_batch(settings, consumer, producer, store, batch_records)
                logger.info("analytics batch persisted: %s events to %s", event_count, lake_objects)
            except Exception:
                logger.exception("analytics batch failed; leaving Kafka offsets uncommitted")
                for topic_partition, records in batch_records.items():
                    if records:
                        consumer.seek(topic_partition, records[0].offset)
                await asyncio.sleep(settings.analytics_retry_delay_seconds)
    finally:
        await consumer.stop()
        await producer.stop()


if __name__ == "__main__":
    asyncio.run(main())
