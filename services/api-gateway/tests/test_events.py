from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from cortex.events import EventEnvelope, FaceDetection, VisionDetection
from cortex.face_scanner import parse_video_source, resolve_cascade_path


def test_event_envelope_round_trips_with_versioned_contract() -> None:
    event = EventEnvelope(
        event_type="vision.detection",
        source="vision-service",
        event_time=datetime.now(UTC),
        payload={"camera_id": "CAM-001"},
    )

    restored = EventEnvelope.model_validate_json(event.model_dump_json())

    assert restored.event_id == event.event_id
    assert restored.schema_version == "1.0"
    assert restored.event_time.tzinfo is not None


def test_detection_rejects_biometric_or_unknown_fields() -> None:
    detection = {
        "track_candidate": "TRACK-001",
        "object_class": "PERSON",
        "confidence": 0.93,
        "bbox": [1, 2, 3, 4],
        "camera_id": "CAM-001",
        "longitude": -43.17,
        "latitude": -22.90,
        "velocity_mps": 1.2,
        "direction_degrees": 80,
        "identity": "not-allowed",
    }

    with pytest.raises(ValidationError):
        VisionDetection.model_validate(detection)


def test_face_detection_contains_no_identity_or_biometric_template() -> None:
    detection = {
        "camera_id": "CAM-001",
        "bbox": [24, 45, 70, 70],
        "frame_width": 1920,
        "frame_height": 1080,
        "embedding": "not-allowed",
    }

    with pytest.raises(ValidationError):
        FaceDetection.model_validate(detection)


def test_video_source_accepts_camera_index_and_rtsp_url() -> None:
    assert parse_video_source("0") == 0
    assert parse_video_source("rtsp://camera.example/live") == "rtsp://camera.example/live"


def test_face_cascade_asset_is_available() -> None:
    assert resolve_cascade_path().is_file()
