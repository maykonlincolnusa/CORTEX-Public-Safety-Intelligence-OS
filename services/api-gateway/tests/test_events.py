from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from cortex.events import EventEnvelope, VisionDetection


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
