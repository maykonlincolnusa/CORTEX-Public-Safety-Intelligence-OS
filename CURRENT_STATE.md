# Current State

Last assessed: 2026-08-22

## Repository

The `CORTEX` workspace was empty when this project phase began. No application source, dependency manifests, containers, databases, frontend, services, migrations, or reusable modules were present inside this directory.

## Found stack and functionality

| Area | Status before this phase |
| --- | --- |
| Frontend | Not present |
| Backend | Not present |
| Database | Not present |
| Event stream | Not present |
| Infrastructure | Not present |
| Tests | Not present |
| Documentation | Not present |

## Reusable code

There was no CORTEX-specific code to reuse. The implementation therefore starts with a narrow, executable vertical slice rather than placeholder microservices.

## Initial gaps and technical risks

- Docker Engine/Compose is not installed in the current development environment, so the full local container composition cannot be run here.
- A production deployment needs secret management, TLS, OIDC integration, network policies, retention governance, and an external security review before it handles non-synthetic operational data.
- Computer vision in this phase is deliberately a synthetic detector. It produces non-identifying observations and establishes the contract for a future OpenCV/ONNX adapter.

## Delivered through Phase 4

- A React operator console, FastAPI gateway, JWT issuance/refresh flow, PostgreSQL/PostGIS schema, Redis operational state, Redpanda event stream, and WebSocket updates.
- OpenCV camera adapters for non-identifying object and face-presence detection, temporary local tracking, and a correlation worker that creates reviewable incidents.
- A ClickHouse and MinIO/Parquet analytics pipeline with at-least-once delivery, source-event provenance, a sanitized dead-letter topic, historical 24-hour aggregates, and an analytics panel in CORTEX Command.
- Docker Compose services for local development plus a Kubernetes workload overlay that treats ClickHouse and MinIO as externally managed dependencies.

## Current execution limitations

- Docker Engine/Compose is not installed in this environment, so the full local container composition has not been executed here.
- `kubectl` is installed, but no Kubernetes context is configured, so manifests have been rendered and validated but not applied to a cluster.
- Production still requires a managed identity provider, secret manager, TLS termination, network policies, retention governance, audit service, and an external security review before handling non-synthetic operational data.
