"""vision pipeline (initial): sampled frames -> raw local detections.

fretboard geometry and finger-to-string/fret mapping are not implemented yet, so frames are
stored as raw observations and are never used to generate tab.
"""

from pathlib import Path

from app.ai.interfaces import ObjectDetector
from app.media.ffmpeg import sample_frames
from app.pipelines.ir import VisionFrame


def analyze_video(
    video_path: Path, detector: ObjectDetector, *, interval_seconds: float, max_frames: int
) -> list[VisionFrame]:
    return [
        VisionFrame(t=t, detections=detector.detect(frame))
        for t, frame in sample_frames(video_path, interval_seconds, max_frames)
    ]
