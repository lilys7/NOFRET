"""sampled frames -> raw detections plus uncertain geometry and finger observations.

vision never generates tab in this phase. suitable_for_tab stays false on every frame.
"""

from pathlib import Path

from app.ai.interfaces import Detection, ObjectDetector
from app.media.ffmpeg import sample_frames
from app.pipelines.ir import VisionFrame
from app.pipelines.vision.capo_detector import inspect_capo
from app.pipelines.vision.finger_detector import detect_fingers
from app.pipelines.vision.finger_position_mapper import map_fingers
from app.pipelines.vision.geometry_estimator import estimate_geometry
from app.pipelines.vision.guitar_detector import detect_guitars
from app.pipelines.vision.tracking import BoxTracker, attach_finger_tracks


def observe_frame(
    t: float,
    detections: list[Detection],
    tracker: BoxTracker,
    *,
    class_names: list[str] | None = None,
) -> VisionFrame:
    geometry = estimate_geometry(detections)
    fingers = map_fingers(detect_fingers(detections), geometry)
    tracks = tracker.update(
        [item for item in detections if item.class_name in {"finger", "fretboard"}]
    )
    fingers = attach_finger_tracks(fingers, tracks)
    notes = [
        "raw detections are stored separately from inferred finger positions",
        "vision observations are not used to generate tab",
    ]
    if not detect_guitars(detections):
        notes.append("no guitar/body class is available from the current detector")
    return VisionFrame(
        t=t,
        detections=detections,
        geometry=geometry,
        fingers=fingers,
        capo=inspect_capo(detections, class_names),
        tracks=tracks,
        notes=notes,
        suitable_for_tab=False,
    )


def analyze_video(
    video_path: Path,
    detector: ObjectDetector,
    *,
    interval_seconds: float,
    max_frames: int,
    class_names: list[str] | None = None,
) -> list[VisionFrame]:
    tracker = BoxTracker()
    frames: list[VisionFrame] = []
    for t, frame in sample_frames(video_path, interval_seconds, max_frames):
        frames.append(observe_frame(t, detector.detect(frame), tracker, class_names=class_names))
    return frames
