# CORTEX Architecture

## Implemented operational and analytics slices

The current implementation proves an operational path and a Phase 4 data path using non-identifying observations:

```mermaid
flowchart LR
    V[Vision service] -->|source events| R[(Redpanda)]
    R --> T[Tracking worker]
    T --> P[(PostgreSQL + PostGIS)]
    T --> S[(Redis operational state)]
    T -->|Redis pub/sub| W[WebSocket gateway]
    R --> Q[Analytics worker]
    Q --> H[(ClickHouse)]
    Q --> M[(MinIO / Parquet Bronze)]
    P --> A[FastAPI read API]
    H --> A
    W --> C[CORTEX Command]
    A --> C
```

## Responsibilities

| Component | Responsibility |
| --- | --- |
| `apps/operator-console` | Browser operator console with a map, live tracks, event stream, health, and simulation controls. |
| `services/api-gateway` | Versioned REST API, JWT token issuance, WebSocket fan-out, health/readiness endpoints, and read models. |
| `services/vision-service` | Camera or synthetic sensor/vision adapter that emits versioned detection events. It is intentionally non-biometric. |
| `services/tracking-service` | Idempotent detection consumer that upserts temporary tracks and publishes operational updates. |
| `services/event-correlation` | Consumes independent tracking events, finds configured person/vehicle spatiotemporal relations, and creates reviewable incidents. |
| `services/analytics-worker` | Dedicated consumer group that writes immutable source event batches to ClickHouse and MinIO Bronze Parquet. |
| Redpanda | Durable event log and consumer boundary. |
| PostgreSQL/PostGIS | Authoritative operational record and geospatial track location. |
| Redis | Low-latency operational state, simulator control, and transient real-time fan-out. |
| ClickHouse | Query-optimized historical event store backing the analytics overview. |
| MinIO | S3-compatible object storage for immutable, date-partitioned Bronze Parquet batches. |

## Event contract

Every stream record uses a versioned envelope. `event_time` describes when the observation happened; `ingestion_time` describes when CORTEX received it. Consumers that derive mutable operational state record `event_id` before deriving state, which makes repeat delivery safe. The analytics pipeline retains `event_id` and Kafka provenance so later lake jobs can deduplicate at-least-once deliveries.

```json
{
  "event_id": "uuid",
  "event_type": "vision.detection",
  "schema_version": "1.0",
  "source": "vision-service",
  "event_time": "2026-08-22T00:00:00Z",
  "ingestion_time": "2026-08-22T00:00:01Z",
  "correlation_id": "uuid",
  "trace_id": "uuid",
  "payload": {}
}
```

## Boundaries and security

- This slice stores temporary operational `track_id` values, not civil identity or biometric identity.
- No facial recognition, protected-trait inference, crime-intent inference, or government-data integration is included.
- The analytical lake receives event envelopes, not video frames, biometric templates, or identity matches.
- JWTs carry organization and role claims. Production must replace bootstrap credentials with an identity provider and secret manager.
- Sensitive access should emit `audit.event`; the event type and schema are reserved for the audit service introduced in a later slice.

## Phase 4 storage and delivery

`analytics-worker` consumes `sensor.raw`, `vision.detection`, `vision.face_detected`, `tracking.created`, `tracking.updated`, `incident.created`, and `incident.updated` through its own `cortex-analytics-v1` consumer group. It stores the event envelope in ClickHouse's `events` table and writes a Zstandard-compressed Parquet object to `bronze/events/event_date=YYYY-MM-DD/` in MinIO. `vision.face_detected` remains a non-identifying face-presence signal; the analytics layer receives no frame, embedding, identity, or demographic data.

Offsets are committed after both sinks succeed. This is at-least-once delivery: a retry can produce more than one immutable Bronze object for a source event. ClickHouse uses `ReplacingMergeTree` ordered by `event_id` to make the queryable event representation convergent. Consumers must treat Parquet objects as immutable batches and deduplicate by `event_id` when building later Silver or Gold datasets.

No intermediate Redpanda Bronze, Silver, or Gold topics are created. The immutable source topics are the integration boundary; a stage topic should be introduced only when a distinct downstream service needs independent retention, access control, or scaling.

Malformed source envelopes are handled separately from transient sink failures. The worker retries transient ClickHouse/MinIO failures without committing the source offset. An envelope that cannot be safely parsed is published to `analytics.dlq` as quarantine metadata (source topic, partition, offset, error class, and payload hash), then its source offset may be committed. The DLQ is retained for seven days in the local topology and must be ACL-restricted in production to the analytics writer and approved remediation/audit consumers.

## Kubernetes deployment model

The Kubernetes overlay deploys the API gateway, tracking worker, vision worker, event-correlation worker, analytics worker, and operator console with non-root containers, resource limits, health probes where applicable, a dedicated service account, horizontal scaling for the stateless API, and an ingress. Stateful dependencies, including ClickHouse and MinIO, remain external to the application workload and are injected only through the `cortex-runtime` Secret. This keeps database credentials and broker endpoints out of source control and allows them to be provided by a managed data platform or an independently operated in-cluster data plane.
