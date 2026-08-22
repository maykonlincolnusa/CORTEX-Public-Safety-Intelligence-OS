# Development

## Services

Run all dependencies and the vertical slice with `docker compose up --build`. The browser console is at port 5173, the gateway at port 8000, Redpanda at 19092, PostgreSQL at 5432, and Redis at 6379.

The first startup initializes PostGIS and the Redpanda topics. The tracking worker starts after these dependencies are healthy.

## Camera mode

Set `CORTEX_VISION_MODE=camera` and `CORTEX_VIDEO_SOURCE` to `0`, a MP4 path, or an RTSP URL before starting the vision service. The default `auto` object detector uses OpenCV HOG for people. To use YOLO object classes, mount a compatible ONNX model inside the container and set `CORTEX_ONNX_MODEL_PATH` to its container path. Do not commit camera credentials or model files containing restricted data.

## Local frontend

```powershell
cd apps/operator-console
npm install
npm run dev
```

Set `VITE_API_URL` to an accessible gateway, for example `http://localhost:8000/api/v1`.

## Code conventions

- Python uses typed Pydantic contracts at service boundaries.
- Stream consumers must guard all derived writes with `processed_events.event_id`.
- Events are append-only records; corrections are new events.
- Use UTC ISO-8601 timestamps.
