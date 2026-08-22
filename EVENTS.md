# Events

## Topics in this slice

| Topic | Producer | Consumer | Purpose |
| --- | --- | --- | --- |
| `sensor.raw` | vision service | analytics worker | Raw source metadata for the immutable analytics stream. |
| `vision.detection` | vision service | tracking service, analytics worker | Object observations from the simulator, OpenCV HOG, or an ONNX YOLO model; no biometric identity. |
| `vision.face_detected` | vision service | authorized downstream consumers, analytics worker | Face-presence signal with a bounding box only; no image, identity, embedding, or demographics. |
| `tracking.created` | tracking service | event correlation, analytics worker | First observation for a temporary track. |
| `tracking.updated` | tracking service | event correlation, analytics worker | Latest derived state. Redis separately carries the live operational copy. |
| `incident.created` | event correlation | analytics worker | A reviewable person/vehicle spatiotemporal relation. Redis separately carries the live operational copy. |
| `incident.updated` | event correlation | analytics worker | New corroborating observation for an open incident. Redis separately carries the live operational copy. |
| `analytics.dlq` | analytics worker | restricted remediation/audit consumers | Seven-day quarantine for malformed analytics source envelopes. Contains metadata, error class, and payload hash, not the raw camera payload. |
| `audit.event` | reserved | reserved | Append-only sensitive access record. |

## Idempotency

Tracking writes `event_id` to `processed_events` in the same database transaction as the derived track state. A duplicate delivery therefore performs no state change and emits no duplicate track update.

## Analytics consumer and lake retention

`analytics-worker` consumes the immutable source topics through `cortex-analytics-v1`, including the non-identifying `vision.face_detected` signal; it does not consume `audit.event` in this slice. It writes each completed batch to ClickHouse and to date-partitioned Bronze Parquet in MinIO before committing its Kafka offsets. The delivery contract is at least once, so Silver and Gold jobs must deduplicate on the envelope `event_id`.

There are intentionally no `bronze`, `silver`, or `gold` Redpanda topics. The lake layer is represented by immutable object-storage batches; add a stage topic only when a new independently operated consumer needs a durable contract that cannot be served by the source topics.

## Poison-message quarantine

The analytics worker retries transient ClickHouse or MinIO failures and does not commit the source offset until both sinks succeed. A malformed source envelope is different: the worker publishes a sanitized record to `analytics.dlq` before committing that source offset, so an invalid record cannot stop the whole partition indefinitely. The quarantine record contains only provenance needed for remediation: source topic, partition, offset, error class, and a payload hash. It must not contain a camera frame, biometric template, identity, or the raw source payload.

The local Compose topology creates `analytics.dlq` with `retention.ms=604800000` (seven days). Production Redpanda/Kafka ACLs must restrict writes to the analytics worker identity and reads to named remediation/audit roles; the topic is not available to operator-console or general analytics consumers.

## Camera detectors

`CORTEX_OBJECT_DETECTOR=auto` uses a mounted ONNX YOLO model when `CORTEX_ONNX_MODEL_PATH` is readable, otherwise it uses OpenCV HOG for person detection. `onnx` requires a compatible COCO YOLOv5 or YOLOv8 ONNX model and supports `PERSON`, `VEHICLE`, `MOTORCYCLE`, and `BICYCLE` operational classes. The model file is an environment-managed asset and is not stored in this repository.
