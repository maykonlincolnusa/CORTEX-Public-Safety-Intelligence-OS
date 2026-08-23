# CORTEX - Public Safety Intelligence OS

CORTEX is an event-driven operational intelligence platform. This repository currently implements a local-first operational and analytics slice: privacy-preserving vision observations flow through Redpanda, an idempotent tracking worker maintains temporary tracks in PostGIS, and an analytics worker persists immutable event batches to ClickHouse and MinIO/Parquet while the CORTEX Command console receives live operational state.

## Quick start

1. Copy `.env.example` to `.env` and replace both development secrets.
2. Install Docker Desktop with Compose.
3. Run `docker compose up --build`.
4. Open `http://localhost:5173`.

The simulator is enabled in the Compose development profile. Use the control in CORTEX Command to pause or resume it. The console uses real REST and WebSocket interfaces; it is not a static mockup. Compose exposes ClickHouse at `http://localhost:8123`, MinIO's S3-compatible API at `http://localhost:9000`, and the MinIO console at `http://localhost:9001` for local inspection.

## Phase 4 data path

`analytics-worker` is an independent Redpanda consumer group. For valid envelopes, it commits offsets only after writing the batch to both destinations:

- ClickHouse stores the queryable event envelope in the `cortex.events` table for the historical analytics API.
- MinIO stores the event envelope and Kafka provenance as Zstandard-compressed Parquet at `bronze/events/event_date=YYYY-MM-DD/batch-<stable-hash>.parquet` in `cortex-lake`.

The current implementation establishes the raw stream and Bronze lake layers. Silver and Gold materializations are deliberately not represented as Redpanda topics; introduce them only when a separately scalable downstream contract requires them. Local Compose sets `CORTEX_CLICKHOUSE_SECURE=false` and `CORTEX_MINIO_SECURE=false`; external endpoints should use TLS and set both flags to `true`.

Malformed source envelopes are quarantined to `analytics.dlq` as sanitized metadata and a payload hash, never as raw camera payload. It is a seven-day, restricted remediation topic rather than a Bronze/Silver/Gold pipeline stage.

## Local validation without Docker

```powershell
cd apps/operator-console
npm install
npm run build

cd ../../services/api-gateway
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest
```

See [DEVELOPMENT.md](DEVELOPMENT.md), [DATA_ARCHITECTURE.md](DATA_ARCHITECTURE.md), [EVENTS.md](EVENTS.md), [API.md](API.md), [PRIVACY.md](PRIVACY.md), and [RUNBOOK.md](RUNBOOK.md).

## Kubernetes

Kubernetes resources are in `infrastructure/kubernetes`. GitHub Actions validates the Kustomize overlay, publishes the two container images to GitHub Container Registry with immutable commit-SHA tags, and provides a protected manual deployment workflow for a configured cluster. The workload overlay includes `analytics-worker`, while PostGIS, Redis, Redpanda/Kafka, ClickHouse, and MinIO remain externally managed dependencies. Create the required runtime secret, meet the data-plane gate, and apply the Kustomize overlay as documented in [infrastructure/kubernetes/README.md](infrastructure/kubernetes/README.md).
