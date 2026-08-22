# Kubernetes deployment

The CORTEX workload manifests deploy application processes only. Provide PostgreSQL with PostGIS, Redis, Redpanda/Kafka, ClickHouse, and MinIO separately, preferably as managed or operator-managed services. Run the SQL initialization script from `infrastructure/docker/postgres/init/001-core.sql` before making the API available.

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
  --from-literal=CORTEX_CLICKHOUSE_HOST='CLICKHOUSE_HOST' `
  --from-literal=CORTEX_CLICKHOUSE_PORT='8123' `
  --from-literal=CORTEX_CLICKHOUSE_DATABASE='cortex' `
  --from-literal=CORTEX_CLICKHOUSE_USER='cortex_analytics' `
  --from-literal=CORTEX_CLICKHOUSE_PASSWORD='replace-with-a-strong-clickhouse-password' `
  --from-literal=CORTEX_CLICKHOUSE_SECURE='true' `
  --from-literal=CORTEX_MINIO_ENDPOINT='MINIO_HOST:9000' `
  --from-literal=CORTEX_MINIO_ACCESS_KEY='cortex-analytics' `
  --from-literal=CORTEX_MINIO_SECRET_KEY='replace-with-a-strong-minio-secret' `
  --from-literal=CORTEX_MINIO_BUCKET='cortex-lake' `
  --from-literal=CORTEX_MINIO_SECURE='true' `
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
kubectl logs deployment/analytics-worker --namespace cortex --tail=100
```

The vision worker is intentionally a single replica because it owns one configured camera or deterministic source. Scale the tracking worker only after Redpanda topic partitions and operational capacity are configured.

## External analytics stores

The `analytics-worker` consumes the immutable source topics with consumer group `cortex-analytics-v1`, initializes the configured ClickHouse database/table, and writes each committed batch to both ClickHouse and MinIO. Start it as a single replica. It can be scaled only after the source-topic partition plan and ClickHouse/MinIO capacity are reviewed.

`CORTEX_ANALYTICS_BATCH_SIZE`, `CORTEX_ANALYTICS_BATCH_WAIT_SECONDS`, and `CORTEX_ANALYTICS_RETRY_DELAY_SECONDS` are non-secret throughput/retry controls in `configmap.yaml`. Keep the retry delay nonzero so a storage outage does not create a tight consumer restart or retry loop.

`CORTEX_CLICKHOUSE_HOST` is a hostname only and `CORTEX_CLICKHOUSE_PORT` is the HTTP port used by the worker (normally `8123`). Set `CORTEX_CLICKHOUSE_SECURE=true` for an external TLS endpoint; the Kubernetes ConfigMap and Secret example default to this. Its principal needs permission to create the configured database/table during the current bootstrap flow and to insert/select from `cortex.events`. For a managed production service, pre-provision the schema and replace that bootstrap permission with least-privilege table grants when the worker is updated to no longer issue DDL.

`CORTEX_MINIO_ENDPOINT` must be an S3-compatible `host:port` value without a URL scheme. Set `CORTEX_MINIO_SECURE=true` for an external TLS endpoint; the Kubernetes ConfigMap and Secret example default to this. Its access key needs bucket existence/create permission for the first startup and object write permission under the configured `bronze/` prefix. Pre-create `CORTEX_MINIO_BUCKET` when the storage policy prohibits bucket creation from workloads.

No ClickHouse or MinIO StatefulSets are included in this overlay. Their endpoints and credentials are only supplied through `cortex-runtime`; see [secrets.example.yaml](secrets.example.yaml) for the complete key set.

The analytics worker retries transient sink failures without committing source offsets. A malformed source envelope is quarantined to `analytics.dlq` as source provenance, error class, and a payload hash before its source offset is committed. Configure that topic with seven-day retention and Kafka ACLs that allow only the analytics worker to write and named remediation/audit principals to read it. It must never carry a frame, biometric template, identity, or raw source payload.

## Authorized camera face detection

Set `CORTEX_VISION_MODE=camera` and provide `CORTEX_VIDEO_SOURCE` in the runtime Secret to enable OpenCV camera scanning. It supports a local camera index, MP4 path, or RTSP URL. The worker emits only `vision.face_detected` bounding-box events; it does not retain frames, generate a biometric template, identify people, or compare against a database.

## Object detection with ONNX YOLO

For person, vehicle, motorcycle, and bicycle detection, mount a COCO-compatible YOLOv5 or YOLOv8 ONNX model in the vision-service pod. Set `CORTEX_OBJECT_DETECTOR=onnx` and `CORTEX_ONNX_MODEL_PATH` to the mounted path. The container otherwise falls back to OpenCV HOG person detection when `CORTEX_OBJECT_DETECTOR=auto`.
