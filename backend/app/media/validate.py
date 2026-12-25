"""validate uploaded media with magic bytes and ffprobe. never execute the file."""

from pathlib import Path

from app.core.config import Settings, get_settings
from app.media.ffmpeg import MediaError, probe

ALLOWED_SUFFIXES = {".mp4", ".mov", ".m4a", ".mp3", ".wav", ".webm", ".flac"}


class UploadValidationError(Exception):
    pass


def sniff_container(header: bytes) -> str | None:
    if len(header) >= 12 and header[4:8] == b"ftyp":
        return "mp4"
    if header.startswith(b"RIFF") and header[8:12] == b"WAVE":
        return "wav"
    if header.startswith(b"ID3") or header[:2] in {b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"}:
        return "mp3"
    if header.startswith(b"fLaC"):
        return "flac"
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    return None


def validate_media_file(path: Path, settings: Settings | None = None) -> float:
    cfg = settings or get_settings()
    if not path.is_file():
        raise UploadValidationError("uploaded file is missing")
    size = path.stat().st_size
    if size <= 0:
        raise UploadValidationError("uploaded file is empty")
    if size > cfg.max_upload_bytes:
        raise UploadValidationError("uploaded file is larger than the allowed size")
    header = path.read_bytes()[:16]
    if sniff_container(header) is None:
        raise UploadValidationError("unsupported media source or file type")
    try:
        info = probe(path)
    except MediaError as exc:
        raise UploadValidationError(str(exc)) from exc
    if not info.has_audio:
        raise UploadValidationError("uploaded media has no audio track")
    if info.duration <= 0:
        raise UploadValidationError("could not read media duration")
    if info.duration > cfg.max_media_duration_seconds:
        raise UploadValidationError("uploaded media is longer than the allowed duration")
    return info.duration
