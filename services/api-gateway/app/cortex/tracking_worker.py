from __future__ import annotations

import asyncio
import json
import logging

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from redis.asyncio import Redis

from cortex.database import Database
from cortex.events import EventEnvelope, VisionDetection, new_event
from cortex.logging import configure_logging
from cortex.settings import get_settings

logger = logging.getLogger(__name__)


def json_default(value: object) -> str:
    return str(value)


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    database = await Database.connect(settings.database_url)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    producer = AIOKafkaProducer(bootstrap_servers=settings.kafka_bootstrap_servers)
    consumer = AIOKafkaConsumer(
        "vision.detection",
        bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id="cortex-tracking-v1",
        enable_auto_commit=False,
        auto_offset_reset="earliest",
    )
    await producer.start()
    await consumer.start()
    logger.info("tracking-service started")
    try:
        async for message in consumer:
            try:
                event = EventEnvelope.model_validate_json(message.value)
                detection = VisionDetection.model_validate(event.payload)
                track = await database.process_detection(event, detection)
                if track is not None:
                    event_name = "created" if track.pop("created") else "updated"
                    track_event = new_event(
                        event_type=f"tracking.{event_name}", source="tracking-service", payload={"track": track}
                    )
                    await producer.send_and_wait(
                        track_event.event_type,
                        track_event.model_dump_json().encode("utf-8"),
                        key=track["track_id"].encode("utf-8"),
                    )
                    tracks = await database.list_tracks(100)
                    await redis.set("operational:active_tracks", json.dumps(tracks, default=json_default))
                    await redis.publish(
                        "cortex:realtime",
                        json.dumps({"type": track_event.event_type, "data": track}, default=json_default),
                    )
                    logger.info("track %s %s", track["track_id"], event_name)
                await consumer.commit()
            except Exception:
                logger.exception("Unable to process event; leaving Kafka offset uncommitted")
                await asyncio.sleep(1)
    finally:
        await consumer.stop()
        await producer.stop()
        await redis.aclose()
        await database.close()


if __name__ == "__main__":
    asyncio.run(main())
