from __future__ import annotations

from dataclasses import dataclass

from cortex.object_detection import ObjectDetection


@dataclass(slots=True)
class CandidateTrack:
    track_id: str
    object_class: str
    centroid: tuple[float, float]
    last_seen_monotonic: float


class CentroidAssociationTracker:
    """Creates short-lived, camera-local observation IDs without identifying a person."""

    def __init__(self, camera_id: str, max_distance_pixels: float = 120, max_age_seconds: float = 3) -> None:
        self.camera_id = camera_id
        self.max_distance_squared = max_distance_pixels**2
        self.max_age_seconds = max_age_seconds
        self.sequence = 0
        self.tracks: dict[str, CandidateTrack] = {}

    def associate(self, detections: list[ObjectDetection], now: float) -> list[tuple[str, ObjectDetection]]:
        self._remove_stale(now)
        remaining_ids = set(self.tracks)
        associations: list[tuple[str, ObjectDetection]] = []
        for detection in detections:
            centroid = self._centroid(detection.bbox)
            candidate_id = self._nearest_compatible(centroid, detection.object_class, remaining_ids)
            if candidate_id is None:
                self.sequence += 1
                candidate_id = f"TRACK-{self.camera_id}-{self.sequence:06d}"
                self.tracks[candidate_id] = CandidateTrack(candidate_id, detection.object_class, centroid, now)
            else:
                candidate = self.tracks[candidate_id]
                candidate.centroid = centroid
                candidate.last_seen_monotonic = now
                remaining_ids.remove(candidate_id)
            associations.append((candidate_id, detection))
        return associations

    def _nearest_compatible(
        self, centroid: tuple[float, float], object_class: str, available_ids: set[str]
    ) -> str | None:
        best_id: str | None = None
        best_distance = self.max_distance_squared
        for candidate_id in available_ids:
            candidate = self.tracks[candidate_id]
            if candidate.object_class != object_class:
                continue
            distance = (candidate.centroid[0] - centroid[0]) ** 2 + (candidate.centroid[1] - centroid[1]) ** 2
            if distance <= best_distance:
                best_id = candidate_id
                best_distance = distance
        return best_id

    def _remove_stale(self, now: float) -> None:
        self.tracks = {
            track_id: track
            for track_id, track in self.tracks.items()
            if now - track.last_seen_monotonic <= self.max_age_seconds
        }

    @staticmethod
    def _centroid(bbox: tuple[int, int, int, int]) -> tuple[float, float]:
        x, y, width, height = bbox
        return x + width / 2, y + height / 2
