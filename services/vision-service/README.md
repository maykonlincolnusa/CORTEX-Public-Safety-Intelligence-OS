# Vision Service

The first vertical slice runs this service as the `cortex.vision_worker` module from the shared Python runtime image. It emits `sensor.raw` and privacy-preserving `vision.detection` events for synthetic camera sources.

Keeping the process in the shared runtime avoids a premature duplicated package while retaining an independently deployable Compose service boundary. A future OpenCV/ONNX adapter belongs behind the same event contract.
