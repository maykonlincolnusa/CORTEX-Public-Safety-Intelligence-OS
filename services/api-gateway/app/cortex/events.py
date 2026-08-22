from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class EventEnvelope(BaseModel):
    """Versioned event contract shared by all first-slice producers and consumers."""

    model_config = ConfigDict(extra="forbid")

    event_id: UUID = Field(default_factory=uuid4)
    event_type: str
    schema_version: str = "1.0"
    source: str
    event_time: datetime
    ingestion_time: datetime = Field(default_factory=lambda: datetime.now(UTC))
    correlation_id: UUID = Field(default_factory=uuid4)
    trace_id: UUID = Field(default_factory=uuid4)
    payload: dict[str, Any]


class VisionDetection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    track_candidate: str
    object_class: str
    confidence: float = Field(ge=0, le=1)
    bbox: tuple[int, int, int, int]
    camera_id: str
    longitude: float = Field(ge=-180, le=180)
    latitude: float = Field(ge=-90, le=90)
    velocity_mps: float = Field(ge=0, le=100)
    direction_degrees: float = Field(ge=0, lt=360)


class FaceDetection(BaseModel):
    """A non-identifying face-presence signal generated locally from a video frame."""

    model_config = ConfigDict(extra="forbid")

    camera_id: str
    bbox: tuple[int, int, int, int]
    detector: Literal["opencv-haar"] = "opencv-haar"
    frame_width: int = Field(gt=0)
    frame_height: int = Field(gt=0)


def new_event(event_type: str, source: str, payload: dict[str, Any]) -> EventEnvelope:
    return EventEnvelope(
        event_type=event_type,
        source=source,
        event_time=datetime.now(UTC),
        payload=payload,
    )
