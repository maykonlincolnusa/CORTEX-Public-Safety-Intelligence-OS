from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from shutil import copy2
from tempfile import gettempdir
from typing import Any

import cv2

from cortex.events import FaceDetection


def parse_video_source(source: str) -> int | str:
    """Accept a local camera index, a file path, or a network stream URL."""
    return int(source) if source.isdecimal() else source


def resolve_cascade_path() -> Path:
    asset_path = Path(__file__).parent / "assets" / "haarcascade_frontalface_default.xml"
    if str(asset_path).isascii():
        return asset_path

    # OpenCV on Windows cannot reliably open cascade paths containing Unicode characters.
    temporary_path = Path(gettempdir()) / "cortex-opencv" / asset_path.name
    temporary_path.parent.mkdir(parents=True, exist_ok=True)
    if not temporary_path.exists() or temporary_path.stat().st_size != asset_path.stat().st_size:
        copy2(asset_path, temporary_path)
    return temporary_path


class OpenCvFaceScanner:
    """Detects faces locally without producing identity, templates, or retained frames."""

    def __init__(self, camera_id: str) -> None:
        cascade_path = resolve_cascade_path()
        self.camera_id = camera_id
        self.cascade = cv2.CascadeClassifier(str(cascade_path))
        if self.cascade.empty():
            raise RuntimeError("OpenCV Haar cascade could not be loaded")

    def detect(self, frame: Any) -> list[FaceDetection]:
        frame_height, frame_width = frame.shape[:2]
        grayscale = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces: Iterable[tuple[int, int, int, int]] = self.cascade.detectMultiScale(
            grayscale,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(36, 36),
        )
        return [
            FaceDetection(
                camera_id=self.camera_id,
                bbox=(int(x), int(y), int(width), int(height)),
                frame_width=int(frame_width),
                frame_height=int(frame_height),
            )
            for x, y, width, height in faces
        ]
