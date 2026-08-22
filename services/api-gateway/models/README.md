# Vision model mounting

The repository intentionally does not version third-party ONNX model binaries. Supply a trusted, licensed, COCO-compatible YOLOv5 or YOLOv8 ONNX model through a mounted volume or approved object storage.

Configure the vision worker with:

```text
CORTEX_VISION_MODE=camera
CORTEX_OBJECT_DETECTOR=onnx
CORTEX_ONNX_MODEL_PATH=/models/yolo.onnx
```

The adapter uses CPU ONNX Runtime and emits only temporary operational object observations. It does not create person identity records.
