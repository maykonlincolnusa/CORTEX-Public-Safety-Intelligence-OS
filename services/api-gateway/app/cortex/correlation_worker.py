from __future__ import annotations

import asyncio
import json
import logging

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from redis.asyncio import Redis

from cortex.database import Database
from cortex.events import EventEnvelope, new_event
from cortex.logging import configure_logging
from cortex.settings import get_settings

logger = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    database = await Database.connect(settings.database_url)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    producer = AIOKafkaProducer(bootstrap_servers=settings.kafka_bootstrap_servers)
    consumer = AIOKafkaConsumer(
        "tracking.created",
        "tracking.updated",
        bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id="cortex-correlation-v1",
        enable_auto_commit=False,
        auto_offset_reset="earliest",
    )
    await producer.start()
    await consumer.start()
    logger.info("event-correlation started")
    try:
        async for message in consumer:
            try:
                event = EventEnvelope.model_validate_json(message.value)
                incident = await database.correlate_track_event(
                    event, settings.correlation_radius_meters, settings.correlation_window_seconds
                )
                if incident is not None:
                    event_name = "created" if incident.pop("created") else "updated"
                    incident_event = new_event(
                        f"incident.{event_name}", "event-correlation", {"incident": incident}
                    )
                    await producer.send_and_wait(
                        incident_event.event_type,
                        incident_event.model_dump_json().encode("utf-8"),
                        key=str(incident["incident_id"]).encode("utf-8"),
                    )
                    incidents = await database.list_incidents(100)
                    await redis.set("operational:active_incidents", json.dumps(incidents, default=str))
                    await redis.publish(
                        "cortex:realtime",
                        json.dumps({"type": incident_event.event_type, "data": incident}, default=str),
                    )
                    logger.info("incident %s %s", incident["incident_id"], event_name)
                await consumer.commit()
            except Exception:
                logger.exception("Unable to correlate tracking event; leaving Kafka offset uncommitted")
                await asyncio.sleep(1)
    finally:
        await consumer.stop()
        await producer.stop()
        await redis.aclose()
        await database.close()


if __name__ == "__main__":
    asyncio.run(main())
