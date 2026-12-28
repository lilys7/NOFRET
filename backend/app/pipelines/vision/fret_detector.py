"""fret and inlay-dot boxes from a shared object detector."""

from app.ai.interfaces import Detection


def detect_frets(detections: list[Detection]) -> list[Detection]:
    return [item for item in detections if item.class_name == "fret"]


def detect_dots(detections: list[Detection]) -> list[Detection]:
    return [item for item in detections if item.class_name == "dot"]
