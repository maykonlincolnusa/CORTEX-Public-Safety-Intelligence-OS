# Kubernetes deployment

The CORTEX workload manifests deploy application processes only. Provide PostgreSQL with PostGIS, Redis, and Redpanda/Kafka separately, preferably as managed or operator-managed services. Run the SQL initialization script from `infrastructure/docker/postgres/init/001-core.sql` before making the API available.

## Prerequisites

- Kubernetes 1.28+ with Metrics Server and an NGINX Ingress Controller.
- `kubectl` configured for the intended cluster.
- The GitHub Actions image workflow must complete successfully. If the GHCR package is private, configure an `imagePullSecret` before deployment.
- DNS or a local hosts entry for `cortex.local`; replace the host and the CORS origin in `configmap.yaml` for a real domain, then enable TLS at the ingress.

## Apply

Create the runtime secret without storing any values in Git:

```powershell
kubectl create secret generic cortex-runtime --namespace cortex `
  --from-literal=CORTEX_DATABASE_URL='postgresql://USER:PASSWORD@POSTGRES_HOST:5432/cortex' `
  --from-literal=CORTEX_REDIS_URL='redis://REDIS_HOST:6379/0' `
  --from-literal=CORTEX_KAFKA_BOOTSTRAP_SERVERS='REDPANDA_HOST:9092' `
  --from-literal=CORTEX_JWT_SECRET='replace-with-a-long-random-secret' `
  --from-literal=CORTEX_BOOTSTRAP_OPERATOR_PASSWORD='replace-with-a-strong-bootstrap-password'

kubectl apply -k infrastructure/kubernetes
kubectl rollout status deployment/api-gateway --namespace cortex
kubectl rollout status deployment/operator-console --namespace cortex
```

## Verify

```powershell
kubectl get pods,svc,ingress --namespace cortex
kubectl logs deployment/tracking-service --namespace cortex --tail=100
kubectl logs deployment/vision-service --namespace cortex --tail=100
```

The vision worker is intentionally a single replica because it produces a deterministic synthetic source. Scale the tracking worker only after Redpanda topic partitions and operational capacity are configured.

## Authorized camera face detection

Set `CORTEX_VISION_MODE=camera` and provide `CORTEX_VIDEO_SOURCE` in the runtime Secret to enable OpenCV camera scanning. It supports a local camera index, MP4 path, or RTSP URL. The worker emits only `vision.face_detected` bounding-box events; it does not retain frames, generate a biometric template, identify people, or compare against a database.

## Object detection with ONNX YOLO

For person, vehicle, motorcycle, and bicycle detection, mount a COCO-compatible YOLOv5 or YOLOv8 ONNX model in the vision-service pod. Set `CORTEX_OBJECT_DETECTOR=onnx` and `CORTEX_ONNX_MODEL_PATH` to the mounted path. The container otherwise falls back to OpenCV HOG person detection when `CORTEX_OBJECT_DETECTOR=auto`.
