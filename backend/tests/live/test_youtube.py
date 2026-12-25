"""live youtube data api search. skipped when the key is absent."""

import asyncio

import pytest

from app.core.config import get_settings
from app.integrations.youtube import HttpYoutubeClient

pytestmark = pytest.mark.live


def test_live_youtube_search_returns_embeddable_metadata() -> None:
    settings = get_settings()
    if settings.youtube_api_key is None:
        pytest.skip("youtube api key is not configured")
    page = asyncio.run(HttpYoutubeClient(settings).search("blackbird guitar lesson", max_results=3))
    assert page.videos
    first = page.videos[0]
    assert first.video_id
    assert first.title
    assert first.channel_title
