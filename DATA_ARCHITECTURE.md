# Data Architecture

## Operational and analytical separation

The operational path is optimized for current state: Redpanda delivers source events, PostgreSQL/PostGIS holds authoritative operational records, and Redis serves low-latency state to the CORTEX Command WebSocket path. It should not be used for historical reporting.

The analytical path is independent. `analytics-worker` consumes the immutable source topics in consumer group `cortex-analytics-v1` and persists a completed batch to both ClickHouse and MinIO before committing its Kafka offsets.

```mermaid
flowchart LR
    K[Redpanda source topics] --> W[analytics-worker]
    W --> C[ClickHouse events]
    W --> B[MinIO Bronze Parquet]
    C --> A[/api/v1/analytics/overview]
    A --> U[CORTEX Command]
    B --> S[Future Silver jobs]
    S --> G[Future Gold datasets]
```

## Event identity and delivery

Every source record is a versioned `EventEnvelope`. `event_id` is the business deduplication key; `event_time` and `ingestion_time` are intentionally separate.

The analytics worker delivers at least once. It commits Kafka offsets only after ClickHouse and MinIO accept the batch. A retry can create overlapping Bronze objects, so Silver and Gold jobs must deduplicate on `event_id`. Each Parquet row records `kafka_topic`, `kafka_partition`, and `kafka_offset` for replay investigation.

ClickHouse uses `ReplacingMergeTree` ordered by `event_id`; overview queries use `FINAL` so retry duplicates do not inflate the current dashboard aggregates.

## Storage layout

| Layer | Store | Current responsibility |
| --- | --- | --- |
| Source | Redpanda | Immutable versioned operational events. |
| Queryable history | ClickHouse `cortex.events` | Recent metrics and historical event aggregation. |
| Bronze | MinIO `cortex-lake` | Zstandard Parquet envelopes under `bronze/events/event_date=YYYY-MM-DD/`. |
| Silver | Future job | Validated, normalized, event-id-deduplicated records. |
| Gold | Future job | Governed analytical views and aggregates. |

No Bronze, Silver, or Gold Kafka topics exist in this slice. The source topics remain the durable interface until an independently scalable stage requires a new contract.

## Schema and privacy boundary

The ClickHouse table and Bronze files retain the event envelope, including schema version and Kafka provenance. They do not retain image frames, facial embeddings, civil identity, demographic inference, or government-database responses. `vision.face_detected` is only a face-presence bounding-box signal.

Malformed envelopes are not copied as raw payloads. The worker emits a sanitized `analytics.dead_letter` event containing source provenance, the parser error class, and a SHA-256 payload hash. Restrict the seven-day DLQ to the analytics writer and named remediation or audit roles.

## Operations

For local Compose, ClickHouse and MinIO run without TLS for developer convenience. External Kubernetes dependencies must use `CORTEX_CLICKHOUSE_SECURE=true` and `CORTEX_MINIO_SECURE=true`, with credentials supplied through `cortex-runtime` rather than source control.

Retention, legal hold, deletion policy, encryption keys, and access-control policy are deployment decisions. Configure them before non-synthetic data enters the pipeline.
