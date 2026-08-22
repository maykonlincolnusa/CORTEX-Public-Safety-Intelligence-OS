from __future__ import annotations

import asyncio
import logging
import random
from dataclasses import dataclass
from datetime import UTC, datetime

from aiokafka import AIOKafkaProducer
from redis.asyncio import Redis

from cortex.events import EventEnvelope, new_event
from cortex.logging import configure_logging
from cortex.settings import get_settings

logger = logging.getLogger(__name__)


@dataclass
class SimulatedObject:
    track_id: str
    object_class: str
    longitude: float
    latitude: float
    longitude_step: float
    latitude_step: float
    direction_degrees: float
    velocity_mps: float

    def move(self) -> None:
        self.longitude += self.longitude_step
        self.latitude += self.latitude_step
        if not -43.188 < self.longitude < -43.168:
            self.longitude_step *= -1
        if not -22.918 < self.latitude < -22.890:
            self.latitude_step *= -1


SIMULATED_OBJECTS = [
    SimulatedObject("TRACK-8421", "VEHICLE", -43.1802, -22.9052, 0.00019, 0.00004, 78, 12.4),
    SimulatedObject("TRACK-8422", "PERSON", -43.1761, -22.9095, -0.00004, 0.00012, 342, 1.4),
    SimulatedObject("TRACK-8423", "BICYCLE", -43.1839, -22.8991, 0.00012, -0.00008, 118, 4.8),
]


async def publish(producer: AIOKafkaProducer, topic: str, event: EventEnvelope, key: str) -> None:
    await producer.send_and_wait(topic, event.model_dump_json().encode("utf-8"), key=key.encode("utf-8"))


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    producer = AIOKafkaProducer(bootstrap_servers=settings.kafka_bootstrap_servers)
    randomizer = random.Random(24)
    await producer.start()
    logger.info("vision-service simulation started")
    try:
        frame = 0
        while True:
            is_enabled = await redis.get("simulation:enabled")
            if is_enabled != "true":
                await asyncio.sleep(0.5)
                continue
            frame += 1
            observation_time = datetime.now(UTC)
            for index, observed in enumerate(SIMULATED_OBJECTS):
                observed.move()
                camera_id = f"CAM-00{(index + frame // 8) % 3 + 1}"
                raw_event = new_event(
                    "sensor.raw",
                    "vision-service",
                    {"camera_id": camera_id, "frame": frame, "simulation": True},
                )
                raw_event.event_time = observation_time
                detection = {
                    "track_candidate": observed.track_id,
                    "object_class": observed.object_class,
                    "confidence": round(randomizer.uniform(0.87, 0.98), 3),
                    "bbox": [160 + index * 80, 120, 80, 120],
                    "camera_id": camera_id,
                    "longitude": observed.longitude,
                    "latitude": observed.latitude,
                    "velocity_mps": observed.velocity_mps,
                    "direction_degrees": observed.direction_degrees,
                }
                detection_event = EventEnvelope(
                    event_type="vision.detection",
                    source="vision-service",
                    event_time=observation_time,
                    correlation_id=raw_event.correlation_id,
                    trace_id=raw_event.trace_id,
                    payload=detection,
                )
                await publish(producer, "sensor.raw", raw_event, camera_id)
                await publish(producer, "vision.detection", detection_event, observed.track_id)
            await asyncio.sleep(1.25)
    finally:
        await producer.stop()
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
