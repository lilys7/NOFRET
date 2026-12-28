"""guitar/body detections. the candidate model has no guitar class, so this stays empty."""

from app.ai.interfaces import Detection

GUITAR_CLASS_NAMES = frozenset({"guitar", "body", "instrument"})


def detect_guitars(detections: list[Detection]) -> list[Detection]:
    return [item for item in detections if item.class_name in GUITAR_CLASS_NAMES]
