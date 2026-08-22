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

## Implemented direction

The first increment adds a React operator console, FastAPI gateway, simulation/vision producer, idempotent tracking worker, PostGIS schema, Redis operational state, Redpanda topics, WebSocket updates, contract tests, and a Docker Compose development topology.
