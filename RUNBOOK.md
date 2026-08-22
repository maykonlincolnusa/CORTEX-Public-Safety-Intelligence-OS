# Runbook

## Empty map or no tracks

1. Check `http://localhost:8000/healthz` and `http://localhost:8000/readyz`.
2. Inspect `vision-service` and `tracking-service` container logs.
3. Verify `rpk topic list --brokers=redpanda:9092` from the Redpanda container.
4. Confirm Redis is reachable and `simulation:enabled` is `true`.

## Duplicate tracks

Inspect `processed_events` and the tracking service logs. Repeated Kafka delivery must be ignored by `event_id`; do not delete event history to mask an issue.
