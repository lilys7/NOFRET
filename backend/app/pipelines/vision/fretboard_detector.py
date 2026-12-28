"""fretboard boxes from a shared object detector."""

from app.ai.interfaces import Detection


def detect_fretboards(detections: list[Detection]) -> list[Detection]:
    boards = [item for item in detections if item.class_name == "fretboard"]
    return sorted(boards, key=lambda item: item.confidence, reverse=True)
