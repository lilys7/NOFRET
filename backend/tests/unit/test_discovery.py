"""youtube query helpers, duration parsing, and upload sniffing."""

import asyncio
from pathlib import Path

import pytest

from app.integrations.youtube import (
    HttpYoutubeClient,
    YoutubeNotConfigured,
    discovery_query,
    parse_iso8601_duration,
)
from app.media.validate import UploadValidationError, sniff_container, validate_media_file
from tests.conftest import make_settings


def test_parse_youtube_duration() -> None:
    assert parse_iso8601_duration("PT1H2M3S") == 3723
    assert parse_iso8601_duration("PT15M") == 900
    assert parse_iso8601_duration("nonsense") is None


def test_discovery_query_adds_guitar_context() -> None:
    assert discovery_query("blackbird", "song") == "blackbird guitar lesson"
    assert discovery_query("beatles guitar tutorial", "artist") == "beatles guitar tutorial"


def test_sniff_container_accepts_known_headers() -> None:
    assert sniff_container(b"xxxxftypisom") == "mp4"
    assert sniff_container(b"RIFF....WAVE") == "wav"
    assert sniff_container(b"not-media-bytes") is None


def test_validate_rejects_unsupported_bytes(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("not media")
    with pytest.raises(UploadValidationError, match="unsupported"):
        validate_media_file(path)


def test_missing_youtube_key_is_a_clear_error() -> None:
    client = HttpYoutubeClient(make_settings(youtube_api_key=None))
    with pytest.raises(YoutubeNotConfigured, match="youtube api key is not configured"):
        asyncio.run(client.search("blackbird"))
