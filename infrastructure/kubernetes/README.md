# Kubernetes deployment

The CORTEX workload manifests deploy application processes only. Provide PostgreSQL with PostGIS, Redis, Redpanda/Kafka, ClickHouse, and MinIO separately, preferably as managed or operator-managed services. The data plane must be ready before the workers are applied.

## Prerequisites

- Kubernetes 1.28+ with Metrics Server and an NGINX Ingress Controller.
- `kubectl` configured for the intended cluster.
- The GitHub Actions image workflow must complete successfully. If the GHCR package is private, configure an `imagePullSecret` before deployment.
- DNS or a local hosts entry for `cortex.local`; replace the host and the CORS origin in `configmap.yaml` for a real domain, then enable TLS at the ingress.

### Data-plane gate

Before applying the workloads, validate these external prerequisites with the credentials that will be placed in `cortex-runtime`:

- For a new PostGIS database, apply `infrastructure/docker/postgres/init/001-core.sql`. For a database created before incident correlation and multi-consumer idempotency, apply `data/migrations/002_incident_correlation.sql` after its existing schema instead. Do not point a workload at an uninitialized database.
- Provision Redis, ClickHouse, and MinIO over the expected network paths. The API must be able to `PING` Redis; the analytics principal must be able to query/insert ClickHouse; the object-store principal must be able to create or write the configured bucket.
- Create `sensor.raw`, `vision.detection`, `vision.face_detected`, `tracking.created`, `tracking.updated`, `incident.created`, `incident.updated`, and `audit.event` before starting the Kafka consumers. Create `analytics.dlq` with seven-day retention. Apply Kafka ACLs so each worker has only the consume/produce permissions it needs, and restrict the DLQ to remediation and audit principals.
- Configure DNS, TLS trust, and egress from the `cortex` namespace to every external endpoint. For an authorized RTSP camera, provide an egress route to the camera; a physical node camera also requires a device plugin and node-specific pod configuration, which this restricted baseline intentionally does not include.

## Apply

Create the namespace first, then create the runtime secret without storing any values in Git:

```powershell
kubectl apply -f infrastructure/kubernetes/namespace.yaml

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
```

### Private GHCR packages

No pull secret is needed when the two GHCR packages are public. For private packages, create a registry secret in `cortex` with a GitHub token authorized for `read:packages`, then attach it to the dedicated workload service account before applying the full overlay:

```powershell
kubectl create secret docker-registry cortex-ghcr --namespace cortex `
  --docker-server=ghcr.io `
  --docker-username='GITHUB_USERNAME' `
  --docker-password='GITHUB_TOKEN_WITH_READ_PACKAGES'

kubectl apply -f infrastructure/kubernetes/serviceaccount.yaml
kubectl patch serviceaccount cortex-runtime --namespace cortex --type merge `
  --patch '{"imagePullSecrets":[{"name":"cortex-ghcr"}]}'
```

The pull secret and service-account patch remain cluster configuration; do not add either credential to Git. The deployment workflow verifies `cortex-runtime` but does not create registry credentials.

### Apply the workload

```powershell
kubectl apply -k infrastructure/kubernetes
kubectl rollout status deployment/api-gateway --namespace cortex
kubectl rollout status deployment/operator-console --namespace cortex
```

## GitHub Actions delivery

`Build and publish CORTEX images` renders this Kustomize overlay for pull requests and changes to `main`. On `main`, it publishes both a full Git commit SHA tag and the convenience `main` tag to GitHub Container Registry. Use the full 40-character commit SHA for a reproducible deployment version; the workflow summary also records each immutable image digest.

The published console is compiled for the same-origin `/api/v1` route and with `VITE_AUTH_REQUIRED=true`, matching `CORTEX_DEMO_MODE=false` in the Kubernetes ConfigMap. On a fresh database, the API creates the initial `operator` account using `CORTEX_BOOTSTRAP_OPERATOR_PASSWORD`; changing that secret later does not rotate an account that already exists.

`Deploy CORTEX to Kubernetes` is deliberately manual. It never runs as a consequence of a push. Before using it, create a protected GitHub Environment (for example, `production`) and add an environment secret named `CORTEX_KUBECONFIG_B64`. Its value is a base64-encoded kubeconfig for a namespace-scoped deployment identity. In PowerShell, encode an existing kubeconfig without printing its content:

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("$HOME/.kube/config"))
```

The deployment identity needs only the namespace access required to read `cortex-runtime`, apply the listed workload resources, and read rollout status. Keep `cortex-runtime`, image-pull credentials, and all data-service credentials outside Git. The `cortex` namespace and `cortex-runtime` Secret must already exist before dispatching the workflow.

After the image workflow succeeds, open the deploy workflow in GitHub Actions, select the protected Environment, and enter the exact source commit SHA. The workflow checks the runtime Secret, renders the overlay in the runner, replaces every application image with that SHA tag, omits the already-existing Namespace resource so a namespace-scoped identity is sufficient, applies the result using server-side apply, and waits for each workload rollout. It does not modify the committed Kustomize files.

## Verify

```powershell
kubectl get pods,svc,ingress --namespace cortex
kubectl logs deployment/tracking-service --namespace cortex --tail=100
kubectl logs deployment/vision-service --namespace cortex --tail=100
kubectl logs deployment/analytics-worker --namespace cortex --tail=100
```

The vision worker is intentionally a single replica because it owns one configured camera or deterministic source. Scale the tracking worker only after Redpanda topic partitions and operational capacity are configured.

The HTTP deployments use rolling updates with a zero-unavailable budget and best-effort host spreading. The single-replica camera and Kafka consumer workloads use `Recreate` so a rollout does not overlap camera ownership or consumer processing. They deliberately do not have synthetic liveness probes: each process exits on an unrecoverable startup failure and Kubernetes restarts it; a meaningful worker health signal should be introduced with the worker itself before adding a probe.

The checked-in image tag is a bootstrap convenience. Before a production apply, use an environment-specific Kustomize overlay that pins each GHCR image to its published digest (or immutable Git SHA tag), so a promotion changes the pod template deterministically. A default-deny `NetworkPolicy` is not included because PostgreSQL, Redis, Kafka, ClickHouse, MinIO, DNS, and ingress-controller identities are deployment-specific. Add a policy in that same environment overlay only after allowing the exact dependency endpoints and ingress-controller namespace.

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
