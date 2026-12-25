"""local object detection for yolov8/yolo11-style onnx exports via onnxruntime.

expects the standard ultralytics export output of shape (1, 4 + num_classes, num_boxes)
with boxes as center-x, center-y, width, height in network input pixels.
"""

from pathlib import Path
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray

from app.ai.errors import ProviderError, ProviderUnavailableError
from app.ai.interfaces import Detection


def letterbox(
    image: NDArray[np.uint8], size: int
) -> tuple[NDArray[np.uint8], float, tuple[float, float]]:
    """resize keeping aspect ratio and pad to a square; returns image, scale and padding."""
    h, w = image.shape[:2]
    scale = min(size / h, size / w)
    new_w, new_h = round(w * scale), round(h * scale)
    resized = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    pad_x, pad_y = (size - new_w) / 2, (size - new_h) / 2
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    top, left = round(pad_y - 0.1), round(pad_x - 0.1)
    canvas[top : top + new_h, left : left + new_w] = resized
    return canvas, scale, (left, top)


def decode_yolo_output(
    output: NDArray[np.float32],
    class_names: list[str],
    *,
    scale: float,
    pad: tuple[float, float],
    conf_threshold: float,
    iou_threshold: float = 0.5,
) -> list[Detection]:
    preds = output[0].T  # (num_boxes, 4 + num_classes)
    if preds.shape[1] != 4 + len(class_names):
        raise ValueError(
            f"model output has {preds.shape[1] - 4} classes, configured {len(class_names)}"
        )
    scores = preds[:, 4:]
    class_ids = scores.argmax(axis=1)
    confidences = scores[np.arange(len(scores)), class_ids]
    keep = confidences >= conf_threshold
    preds, class_ids, confidences = preds[keep], class_ids[keep], confidences[keep]
    if len(preds) == 0:
        return []
    cx, cy, bw, bh = preds[:, 0], preds[:, 1], preds[:, 2], preds[:, 3]
    x1 = (cx - bw / 2 - pad[0]) / scale
    y1 = (cy - bh / 2 - pad[1]) / scale
    boxes_xywh = np.stack([x1, y1, bw / scale, bh / scale], axis=1)
    detections: list[Detection] = []
    for cls in np.unique(class_ids):
        idx = np.where(class_ids == cls)[0]
        kept = cv2.dnn.NMSBoxes(
            boxes_xywh[idx].tolist(), confidences[idx].tolist(), conf_threshold, iou_threshold
        )
        for k in np.array(kept).flatten():
            i = idx[int(k)]
            x, y, w, h = boxes_xywh[i]
            detections.append(
                Detection(
                    class_name=class_names[int(cls)],
                    confidence=round(float(confidences[i]), 4),
                    bbox=(float(x), float(y), float(x + w), float(y + h)),
                )
            )
    return sorted(detections, key=lambda d: (-d.confidence, d.class_name))


class OnnxYoloDetector:
    name = "onnx_yolo"

    def __init__(
        self,
        model_path: Path | None,
        class_names: list[str],
        *,
        input_size: int = 640,
        conf_threshold: float = 0.4,
    ) -> None:
        if model_path is None:
            raise ProviderUnavailableError(
                self.name, "no local vision model configured. set VISION_MODEL_PATH to an onnx file"
            )
        if not model_path.exists():
            raise ProviderUnavailableError(self.name, f"vision model not found at {model_path}")
        self.model = model_path.name
        self._model_path = model_path
        self._class_names = class_names
        self._input_size = input_size
        self._conf_threshold = conf_threshold
        self._session: Any = None

    def load(self) -> None:
        if self._session is not None:
            return
        import onnxruntime as ort

        try:
            self._session = ort.InferenceSession(
                str(self._model_path), providers=["CPUExecutionProvider"]
            )
        except Exception as exc:
            raise ProviderUnavailableError(self.name, f"could not load onnx model: {exc}") from exc

    def detect(self, image_bgr: NDArray[np.uint8]) -> list[Detection]:
        self.load()
        boxed, scale, pad = letterbox(image_bgr, self._input_size)
        rgb = cv2.cvtColor(boxed, cv2.COLOR_BGR2RGB)
        tensor = (rgb.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
        try:
            input_name = self._session.get_inputs()[0].name
            output = self._session.run(None, {input_name: tensor})[0]
            return decode_yolo_output(
                output,
                self._class_names,
                scale=scale,
                pad=pad,
                conf_threshold=self._conf_threshold,
            )
        except Exception as exc:
            raise ProviderError(self.name, f"inference failed: {exc}") from exc
