# API

The gateway prefixes routes with `/api/v1` and exposes OpenAPI at `/docs`.

| Route | Purpose |
| --- | --- |
| `GET /healthz` | Liveness check. |
| `GET /readyz` | Dependency readiness check. |
| `POST /auth/token` | Obtain an access and refresh token for a seeded local operator. |
| `GET /tracks` | Current temporary track read model. |
| `GET /events` | Recent append-only event records. |
| `GET /analytics/overview` | Historical 24-hour aggregates from ClickHouse, or an `available: false` response when the analytics store is unavailable. |
| `GET /operational-state` | Tracks, simulation state, and system health. |
| `POST /simulation/start` | Enable the synthetic source in local demo mode. |
| `POST /simulation/stop` | Disable the synthetic source in local demo mode. |
| `WS /ws/operational` | Live `track.updated` and `system.health` messages. |

When `CORTEX_DEMO_MODE=false`, operational reads, analytics, WebSocket connections, and simulation controls require a Bearer access token issued by `/auth/token`. Demo mode permits unauthenticated local console access only. Production deployment must enforce JWT authorization and an audit entry for operational actions.
