"""media probing, audio extraction and frame sampling via ffmpeg/opencv.

media is treated as untrusted input: it is only ever read by ffprobe/ffmpeg/opencv,
never executed, and processed as a stream to temp files rather than loaded into memory.
"""

import json
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel


class MediaError(Exception):
    pass


class MediaInfo(BaseModel):
    path: str
    format_name: str
    duration: float
    size_bytes: int
    has_audio: bool
    has_video: bool
    width: int | None = None
    height: int | None = None


def _require(tool: str) -> str:
    path = shutil.which(tool)
    if not path:
        raise MediaError(f"{tool} not found on PATH. install ffmpeg (macos: brew install ffmpeg)")
    return path


def probe(path: Path, timeout: float = 60.0) -> MediaInfo:
    if not path.is_file():
        raise MediaError(f"file not found: {path}")
    cmd = [
        _require("ffprobe"),
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=True)
    except subprocess.CalledProcessError as exc:
        raise MediaError(f"unsupported or corrupt media: {exc.stderr.strip()[:300]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise MediaError("ffprobe timed out") from exc
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    fmt = data.get("format", {})
    video = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    try:
        duration = float(fmt.get("duration") or 0.0)
    except ValueError:
        duration = 0.0
    return MediaInfo(
        path=str(path),
        format_name=fmt.get("format_name", "unknown"),
        duration=duration,
        size_bytes=int(fmt.get("size") or path.stat().st_size),
        has_audio=audio is not None,
        has_video=video is not None,
        width=video.get("width") if video else None,
        height=video.get("height") if video else None,
    )


def extract_audio(
    src: Path, dst_wav: Path, sample_rate: int = 22050, timeout: float = 900.0
) -> Path:
    """decode the first audio stream to mono pcm wav."""
    cmd = [
        _require("ffmpeg"),
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-i",
        str(src),
        "-map",
        "0:a:0",
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-c:a",
        "pcm_s16le",
        str(dst_wav),
    ]
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=True)
    except subprocess.CalledProcessError as exc:
        raise MediaError(f"audio extraction failed: {exc.stderr.strip()[:300]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise MediaError("audio extraction timed out") from exc
    return dst_wav


def sample_frames(
    src: Path, interval_seconds: float, max_frames: int, max_width: int = 1280
) -> Iterator[tuple[float, NDArray[np.uint8]]]:
    """yield (timestamp, bgr frame) every `interval_seconds`, at most `max_frames` frames."""
    import cv2

    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        raise MediaError(f"could not open video: {src}")
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
        duration = frame_count / fps if fps > 0 else 0.0
        t, emitted = 0.0, 0
        while emitted < max_frames and (duration == 0.0 or t < duration):
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, frame = cap.read()
            if not ok:
                break
            h, w = frame.shape[:2]
            if w > max_width:
                frame = cv2.resize(frame, (max_width, round(h * max_width / w)))
            yield round(t, 3), np.asarray(frame, dtype=np.uint8)
            emitted += 1
            t += interval_seconds
    finally:
        cap.release()
