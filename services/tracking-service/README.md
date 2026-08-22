# Tracking Service

The first vertical slice runs this service as the `cortex.tracking_worker` module from the shared Python runtime image. It consumes `vision.detection`, enforces idempotency with `processed_events`, writes derived temporary tracks to PostGIS, updates Redis operational state, and emits `tracking.created` or `tracking.updated`.

The process has its own Compose service and consumer group, so it can be extracted to its own build context when scale or deployment ownership justifies it.
