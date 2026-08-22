from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np

from cortex.settings import Settings

logger = logging.getLogger(__name__)

COCO_CLASSES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog",
    "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite",
    "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle", "wine glass",
    "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange", "broccoli",
    "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch", "potted plant", "bed",
    "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "cell phone",
    "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors",
    "teddy bear", "hair drier", "toothbrush",
)
SUPPORTED_CLASSES = {"person", "bicycle", "car", "motorcycle", "bus", "truck"}


@dataclass(frozen=True, slots=True)
class ObjectDetection:
    object_class: str
    confidence: float
    bbox: tuple[int, int, int, int]


class ObjectDetector(Protocol):
    name: str

    def detect(self, frame: Any) -> list[ObjectDetection]: ...


def normalize_class_name(coco_name: str) -> str:
    if coco_name in {"car", "bus", "truck"}:
        return "VEHICLE"
    return coco_name.upper()


class HogPersonDetector:
    name = "opencv-hog"

    def __init__(self) -> None:
        self.detector = cv2.HOGDescriptor()
        self.detector.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    def detect(self, frame: Any) -> list[ObjectDetection]:
        boxes, weights = self.detector.detectMultiScale(
            frame,
            winStride=(8, 8),
            padding=(8, 8),
            scale=1.05,
        )
        detections: list[ObjectDetection] = []
        for box, weight in zip(boxes, weights, strict=True):
            x, y, width, height = (int(value) for value in box)
            raw_score = float(weight[0] if isinstance(weight, np.ndarray) else weight)
            confidence = 1 / (1 + math.exp(-raw_score))
            detections.append(ObjectDetection("PERSON", confidence, (x, y, width, height)))
        return detections


class YoloOnnxDetector:
    name = "onnx-yolo"

    def __init__(self, model_path: Path, confidence_threshold: float = 0.45) -> None:
        import onnxruntime as ort

        self.session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        input_shape = self.session.get_inputs()[0].shape
        self.input_height = int(input_shape[2]) if isinstance(input_shape[2], int) else 640
        self.input_width = int(input_shape[3]) if isinstance(input_shape[3], int) else 640
        self.confidence_threshold = confidence_threshold

    def detect(self, frame: Any) -> list[ObjectDetection]:
        original_height, original_width = frame.shape[:2]
        resized = cv2.resize(frame, (self.input_width, self.input_height), interpolation=cv2.INTER_LINEAR)
        blob = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        output = self.session.run(None, {self.input_name: blob})[0]
        candidates = self._candidates(output)
        boxes: list[list[int]] = []
        scores: list[float] = []
        labels: list[str] = []
        scale_x = original_width / self.input_width
        scale_y = original_height / self.input_height
        for x_center, y_center, width, height, score, class_index in candidates:
            if score < self.confidence_threshold or class_index >= len(COCO_CLASSES):
                continue
            class_name = COCO_CLASSES[class_index]
            if class_name not in SUPPORTED_CLASSES:
                continue
            x = max(0, int((x_center - width / 2) * scale_x))
            y = max(0, int((y_center - height / 2) * scale_y))
            box_width = max(1, int(width * scale_x))
            box_height = max(1, int(height * scale_y))
            boxes.append([x, y, box_width, box_height])
            scores.append(float(score))
            labels.append(normalize_class_name(class_name))

        selected = cv2.dnn.NMSBoxes(boxes, scores, self.confidence_threshold, 0.45)
        return [
            ObjectDetection(labels[int(index)], scores[int(index)], tuple(boxes[int(index)]))
            for index in np.array(selected).flatten()
        ] if len(selected) else []

    def _candidates(self, output: np.ndarray) -> np.ndarray:
        data = np.squeeze(output)
        if data.ndim != 2:
            raise ValueError(f"Unsupported YOLO ONNX output shape: {output.shape}")
        if data.shape[0] in {84, 85}:
            data = data.T
        if data.shape[1] == 85:  # YOLOv5: xywh, objectness, 80 class scores
            objectness = data[:, 4]
            class_scores = data[:, 5:]
            class_indexes = class_scores.argmax(axis=1)
            scores = objectness * class_scores[np.arange(len(data)), class_indexes]
        elif data.shape[1] == 84:  # YOLOv8: xywh, 80 class scores
            class_scores = data[:, 4:]
            class_indexes = class_scores.argmax(axis=1)
            scores = class_scores[np.arange(len(data)), class_indexes]
        else:
            raise ValueError(f"Unsupported YOLO ONNX prediction shape: {data.shape}")
        return np.column_stack((data[:, :4], scores, class_indexes))


def build_object_detector(settings: Settings) -> ObjectDetector:
    model_path = Path(settings.onnx_model_path) if settings.onnx_model_path else None
    wants_onnx = settings.object_detector == "onnx" or (settings.object_detector == "auto" and model_path)
    if wants_onnx:
        if model_path is None or not model_path.is_file():
            if settings.object_detector == "onnx":
                raise RuntimeError("CORTEX_ONNX_MODEL_PATH must reference a readable YOLO ONNX model")
            logger.warning("ONNX model unavailable; falling back to OpenCV HOG person detector")
        else:
            logger.info("using ONNX detector model at %s", model_path)
            return YoloOnnxDetector(model_path)
    logger.info("using OpenCV HOG person detector")
    return HogPersonDetector()
