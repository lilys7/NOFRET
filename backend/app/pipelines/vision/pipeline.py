"""compatibility wrapper around the modular vision pipeline."""

from app.pipelines.vision.vision_pipeline import analyze_video, observe_frame

__all__ = ["analyze_video", "observe_frame"]
