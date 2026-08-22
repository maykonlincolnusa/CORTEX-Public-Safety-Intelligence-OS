# Events

## Topics in this slice

| Topic | Producer | Consumer | Purpose |
| --- | --- | --- | --- |
| `sensor.raw` | vision service | reserved | Raw synthetic source metadata. |
| `vision.detection` | vision service | tracking service | Object observations with no biometric identity. |
| `vision.face_detected` | vision service | authorized downstream consumers | Face-presence signal with a bounding box only; no image, identity, embedding, or demographics. |
| `tracking.created` | tracking service | reserved | First observation for a temporary track. |
| `tracking.updated` | tracking service | API/WebSocket via Redis | Latest derived state. |
| `audit.event` | reserved | reserved | Append-only sensitive access record. |

## Idempotency

Tracking writes `event_id` to `processed_events` in the same database transaction as the derived track state. A duplicate delivery therefore performs no state change and emits no duplicate track update.
