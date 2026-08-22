from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from cortex.camera_tracking import CentroidAssociationTracker
from cortex.events import EventEnvelope, FaceDetection, VisionDetection
from cortex.face_scanner import parse_video_source, resolve_cascade_path
from cortex.object_detection import ObjectDetection, normalize_class_name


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


def test_centroid_tracker_preserves_temporary_candidate_across_nearby_frames() -> None:
    tracker = CentroidAssociationTracker("CAM-001", max_distance_pixels=30)
    first = ObjectDetection("PERSON", 0.8, (10, 10, 20, 40))
    second = ObjectDetection("PERSON", 0.9, (16, 12, 20, 40))

    first_id = tracker.associate([first], now=1.0)[0][0]
    second_id = tracker.associate([second], now=1.5)[0][0]

    assert first_id == second_id
    assert first_id.startswith("TRACK-CAM-001-")


def test_detector_class_mapping_uses_operational_classes() -> None:
    assert normalize_class_name("car") == "VEHICLE"
    assert normalize_class_name("person") == "PERSON"
