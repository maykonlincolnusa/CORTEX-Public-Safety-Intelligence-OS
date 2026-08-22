# CORTEX - Public Safety Intelligence OS

CORTEX is an event-driven operational intelligence platform. This repository currently implements a real, local-first vertical slice: a synthetic vision source emits privacy-preserving detections, Redpanda carries them, an idempotent tracking worker persists temporary tracks in PostGIS and publishes live operational state to the CORTEX Command console.

## Quick start

1. Copy `.env.example` to `.env` and replace both development secrets.
2. Install Docker Desktop with Compose.
3. Run `docker compose up --build`.
4. Open `http://localhost:5173`.

The simulator is enabled in the Compose development profile. Use the control in CORTEX Command to pause or resume it. The console uses real REST and WebSocket interfaces; it is not a static mockup.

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

See [DEVELOPMENT.md](DEVELOPMENT.md), [EVENTS.md](EVENTS.md), [API.md](API.md), [PRIVACY.md](PRIVACY.md), and [RUNBOOK.md](RUNBOOK.md).

## Kubernetes

Kubernetes resources are in `infrastructure/kubernetes`. GitHub Actions builds the two container images and publishes them to GitHub Container Registry when `main` changes. Create the required runtime secret and apply the Kustomize overlay as documented in [infrastructure/kubernetes/README.md](infrastructure/kubernetes/README.md).
