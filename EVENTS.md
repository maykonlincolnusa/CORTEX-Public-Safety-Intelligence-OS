# Events

## Topics in this slice

| Topic | Producer | Consumer | Purpose |
| --- | --- | --- | --- |
| `sensor.raw` | vision service | reserved | Raw synthetic source metadata. |
| `vision.detection` | vision service | tracking service | Object observations from the simulator, OpenCV HOG, or an ONNX YOLO model; no biometric identity. |
| `vision.face_detected` | vision service | authorized downstream consumers | Face-presence signal with a bounding box only; no image, identity, embedding, or demographics. |
| `tracking.created` | tracking service | reserved | First observation for a temporary track. |
| `tracking.updated` | tracking service | API/WebSocket via Redis | Latest derived state. |
| `incident.created` | event correlation | API/WebSocket via Redis | A reviewable person/vehicle spatiotemporal relation. |
| `incident.updated` | event correlation | API/WebSocket via Redis | New corroborating observation for an open incident. |
| `audit.event` | reserved | reserved | Append-only sensitive access record. |

## Idempotency

Tracking writes `event_id` to `processed_events` in the same database transaction as the derived track state. A duplicate delivery therefore performs no state change and emits no duplicate track update.

## Camera detectors

`CORTEX_OBJECT_DETECTOR=auto` uses a mounted ONNX YOLO model when `CORTEX_ONNX_MODEL_PATH` is readable, otherwise it uses OpenCV HOG for person detection. `onnx` requires a compatible COCO YOLOv5 or YOLOv8 ONNX model and supports `PERSON`, `VEHICLE`, `MOTORCYCLE`, and `BICYCLE` operational classes. The model file is an environment-managed asset and is not stored in this repository.
