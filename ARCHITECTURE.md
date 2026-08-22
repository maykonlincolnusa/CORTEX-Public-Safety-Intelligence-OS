# CORTEX Architecture

## Scope of the first vertical slice

The initial implementation proves the operational path below using synthetic, non-identifying observations:

```mermaid
flowchart LR
    V[Vision simulator] -->|vision.detection| R[(Redpanda)]
    R --> T[Tracking worker]
    T --> P[(PostgreSQL + PostGIS)]
    T --> S[(Redis operational state)]
    T -->|Redis pub/sub| W[WebSocket gateway]
    P --> A[FastAPI read API]
    W --> C[CORTEX Command]
    A --> C
```

## Responsibilities

| Component | Responsibility |
| --- | --- |
| `apps/operator-console` | Browser operator console with a map, live tracks, event stream, health, and simulation controls. |
| `services/api-gateway` | Versioned REST API, JWT token issuance, WebSocket fan-out, health/readiness endpoints, and read models. |
| `services/vision-service` | Synthetic sensor/vision adapter that emits versioned detection events. It is intentionally non-biometric. |
| `services/tracking-service` | Idempotent detection consumer that upserts temporary tracks and publishes operational updates. |
| `services/event-correlation` | Consumes independent tracking events, finds configured person/vehicle spatiotemporal relations, and creates reviewable incidents. |
| Redpanda | Durable event log and consumer boundary. |
| PostgreSQL/PostGIS | Authoritative operational record and geospatial track location. |
| Redis | Low-latency operational state, simulator control, and transient real-time fan-out. |

## Event contract

Every stream record uses a versioned envelope. `event_time` describes when the observation happened; `ingestion_time` describes when CORTEX received it. Consumers record `event_id` before deriving state, which makes repeat delivery safe.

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
- JWTs carry organization and role claims. Production must replace bootstrap credentials with an identity provider and secret manager.
- Sensitive access should emit `audit.event`; the event type and schema are reserved for the audit service introduced in a later slice.

## Growth path

The vertical slice provides concrete boundaries for later services: geospatial queries can become a dedicated service, the tracking worker can be independently scaled by Redpanda partition, and ClickHouse/MinIO can consume immutable events without changing the operator read model.

## Kubernetes deployment model

The Kubernetes overlay deploys the API gateway, tracking worker, vision worker, and operator console with non-root containers, resource limits, health probes, a dedicated service account, horizontal scaling for the stateless API, and an ingress. Stateful dependencies remain external to the application workload and are injected only through the `cortex-runtime` Secret. This keeps database credentials and broker endpoints out of source control and allows them to be provided by a managed data platform or an independently operated in-cluster data plane.
