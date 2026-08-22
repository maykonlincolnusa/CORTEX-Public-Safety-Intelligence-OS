from __future__ import annotations

import asyncio
import logging
import random
from dataclasses import dataclass
from datetime import UTC, datetime

from aiokafka import AIOKafkaProducer
from redis.asyncio import Redis

from cortex.camera_tracking import CentroidAssociationTracker
from cortex.events import EventEnvelope, new_event
from cortex.face_scanner import OpenCvFaceScanner, parse_video_source
from cortex.logging import configure_logging
from cortex.object_detection import build_object_detector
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


async def run_simulation(producer: AIOKafkaProducer, redis: Redis) -> None:
    randomizer = random.Random(24)
    logger.info("vision-service simulation started")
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


async def run_camera_pipeline(producer: AIOKafkaProducer) -> None:
    """Read webcam, MP4, or RTSP frames and emit operational observations without identity."""
    settings = get_settings()
    import cv2

    object_detector = build_object_detector(settings)
    candidate_tracker = CentroidAssociationTracker(settings.camera_id)
    face_scanner = OpenCvFaceScanner(settings.camera_id) if settings.face_detection_enabled else None
    source = parse_video_source(settings.video_source)
    last_face_emission = 0.0
    last_object_emission = 0.0
    while True:
        capture = cv2.VideoCapture(source)
        if not capture.isOpened():
            logger.error("Unable to open video source for camera %s", settings.camera_id)
            capture.release()
            await asyncio.sleep(3)
            continue
        logger.info("camera pipeline started for %s with %s", settings.camera_id, object_detector.name)
        try:
            while True:
                successful, frame = capture.read()
                if not successful:
                    logger.warning("Video source ended or became unavailable for %s", settings.camera_id)
                    break
                monotonic_now = asyncio.get_running_loop().time()
                object_detections = object_detector.detect(frame)
                face_detections = face_scanner.detect(frame) if face_scanner else []
                can_emit_objects = (
                    object_detections
                    and monotonic_now - last_object_emission >= settings.object_event_min_interval_seconds
                )
                can_emit_faces = (
                    face_detections and monotonic_now - last_face_emission >= settings.face_event_min_interval_seconds
                )
                if can_emit_objects or can_emit_faces:
                    raw_event = new_event(
                        "sensor.raw",
                        "vision-service",
                        {
                            "camera_id": settings.camera_id,
                            "source_type": "camera",
                            "frame_retained": False,
                            "object_detector": object_detector.name,
                        },
                    )
                    await publish(producer, "sensor.raw", raw_event, settings.camera_id)
                if can_emit_objects:
                    for track_candidate, detection in candidate_tracker.associate(object_detections, monotonic_now):
                        object_event = EventEnvelope(
                            event_type="vision.detection",
                            source="vision-service",
                            event_time=raw_event.event_time,
                            correlation_id=raw_event.correlation_id,
                            trace_id=raw_event.trace_id,
                            payload={
                                "track_candidate": track_candidate,
                                "object_class": detection.object_class,
                                "confidence": round(detection.confidence, 4),
                                "bbox": detection.bbox,
                                "camera_id": settings.camera_id,
                                "longitude": settings.camera_longitude,
                                "latitude": settings.camera_latitude,
                                "velocity_mps": 0,
                                "direction_degrees": 0,
                            },
                        )
                        await publish(producer, "vision.detection", object_event, track_candidate)
                    last_object_emission = monotonic_now
                if can_emit_faces:
                    for detection in face_detections:
                        face_event = EventEnvelope(
                            event_type="vision.face_detected",
                            source="vision-service",
                            event_time=raw_event.event_time,
                            correlation_id=raw_event.correlation_id,
                            trace_id=raw_event.trace_id,
                            payload=detection.model_dump(mode="json"),
                        )
                        await publish(producer, "vision.face_detected", face_event, settings.camera_id)
                    last_face_emission = monotonic_now
                await asyncio.sleep(0)
        finally:
            capture.release()
        await asyncio.sleep(1)


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    producer = AIOKafkaProducer(bootstrap_servers=settings.kafka_bootstrap_servers)
    await producer.start()
    try:
        if settings.vision_mode == "camera":
            await run_camera_pipeline(producer)
        else:
            await run_simulation(producer, redis)
    finally:
        await producer.stop()
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
