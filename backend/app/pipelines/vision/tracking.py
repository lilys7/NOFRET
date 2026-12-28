"""greedy iou tracking for fretboards and fingers across sampled frames."""

from dataclasses import dataclass, field

from app.ai.interfaces import Detection
from app.pipelines.ir import FingerObservation, TrackObservation


def iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union else 0.0


@dataclass
class _Track:
    track_id: int
    class_name: str
    bbox: tuple[float, float, float, float]
    missed: int = 0


@dataclass
class BoxTracker:
    iou_threshold: float = 0.3
    max_missed: int = 2
    _next_id: int = 1
    _tracks: list[_Track] = field(default_factory=list)

    def update(self, detections: list[Detection]) -> list[TrackObservation]:
        unmatched = set(range(len(detections)))
        assigned: dict[int, int] = {}
        for track in self._tracks:
            best_i = -1
            best_iou = self.iou_threshold
            for index in unmatched:
                score = iou(track.bbox, detections[index].bbox)
                if detections[index].class_name == track.class_name and score >= best_iou:
                    best_iou = score
                    best_i = index
            if best_i >= 0:
                unmatched.remove(best_i)
                track.bbox = detections[best_i].bbox
                track.missed = 0
                assigned[best_i] = track.track_id
            else:
                track.missed += 1
        self._tracks = [track for track in self._tracks if track.missed <= self.max_missed]
        observations: list[TrackObservation] = []
        for index, detection in enumerate(detections):
            track_id = assigned.get(index)
            if track_id is None:
                track_id = self._next_id
                self._next_id += 1
                self._tracks.append(
                    _Track(track_id=track_id, class_name=detection.class_name, bbox=detection.bbox)
                )
            observations.append(
                TrackObservation(
                    track_id=track_id,
                    class_name=detection.class_name,
                    bbox=detection.bbox,
                    confidence=detection.confidence,
                )
            )
        return observations


def attach_finger_tracks(
    fingers: list[FingerObservation], tracks: list[TrackObservation]
) -> list[FingerObservation]:
    unused = [track for track in tracks if track.class_name == "finger"]
    updated: list[FingerObservation] = []
    for finger in fingers:
        match = next((track for track in unused if track.bbox == finger.bbox), None)
        if match is not None:
            unused.remove(match)
            updated.append(finger.model_copy(update={"track_id": match.track_id}))
        else:
            updated.append(finger)
    return updated
