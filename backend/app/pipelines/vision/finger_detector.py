"""finger boxes from a shared object detector."""

from app.ai.interfaces import Detection


def detect_fingers(detections: list[Detection]) -> list[Detection]:
    fingers = [item for item in detections if item.class_name == "finger"]
    return sorted(fingers, key=lambda item: item.confidence, reverse=True)
