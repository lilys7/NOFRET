"""vision evaluation helpers. measured counts only; these are not an accuracy claim."""

from __future__ import annotations

import json
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from app.ai.interfaces import ObjectDetector


@dataclass
class FrameEval:
    path: str
    latency_ms: float
    class_counts: dict[str, int]
    detections: list[dict[str, object]]
    capo_class_seen: bool


@dataclass
class VisionEvalReport:
    provider: str
    model: str
    frames: list[FrameEval] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def mean_latency_ms(self) -> float:
        if not self.frames:
            return 0.0
        return sum(frame.latency_ms for frame in self.frames) / len(self.frames)


def _load_bgr(path: Path) -> NDArray[np.uint8]:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"could not read image: {path}")
    return np.asarray(image, dtype=np.uint8)


def evaluate_images(detector: ObjectDetector, paths: list[Path]) -> VisionEvalReport:
    report = VisionEvalReport(provider=detector.name, model=detector.model)
    for path in paths:
        image = _load_bgr(path)
        started = time.perf_counter()
        detections = detector.detect(image)
        latency_ms = (time.perf_counter() - started) * 1000.0
        counts = Counter(det.class_name for det in detections)
        report.frames.append(
            FrameEval(
                path=path.name,
                latency_ms=round(latency_ms, 1),
                class_counts=dict(counts),
                detections=[
                    {
                        "class_name": det.class_name,
                        "confidence": det.confidence,
                        "bbox": [round(v, 1) for v in det.bbox],
                    }
                    for det in detections
                ],
                capo_class_seen=any(det.class_name == "capo" for det in detections),
            )
        )
    return report


def write_report(report: VisionEvalReport, dest: Path) -> None:
    payload = {
        "provider": report.provider,
        "model": report.model,
        "mean_latency_ms": round(report.mean_latency_ms, 1),
        "frames": [asdict(frame) for frame in report.frames],
        "notes": report.notes,
        "accuracy_claim": False,
    }
    dest.write_text(json.dumps(payload, indent=2))
