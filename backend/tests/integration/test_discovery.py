"""search persistence, youtube rejection, and upload ownership."""

from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import httpx
import numpy as np
import pytest
import redis
import soundfile as sf
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.integrations.youtube import HttpYoutubeClient, YoutubeSearchPage, YoutubeVideo
from app.main import create_app
from tests.conftest import make_settings

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def clear_rate_limits() -> None:
    client = redis.Redis.from_url(get_settings().redis_url, decode_responses=True)
    keys = list(client.scan_iter("ratelimit:*"))
    if keys:
        client.delete(*keys)
    client.close()


@dataclass
class FakeYoutube:
    async def search(
        self, query: str, *, page_token: str | None = None, max_results: int = 10
    ) -> YoutubeSearchPage:
        return YoutubeSearchPage(
            videos=[
                YoutubeVideo(
                    video_id="dQw4w9wgGcQ",
                    title=f"{query} lesson",
                    channel_id="chan1",
                    channel_title="Test Teacher",
                    description="demo",
                    thumbnail_url="https://example.com/thumb.jpg",
                    duration_seconds=120,
                    embeddable=True,
                    published_at=None,
                )
            ],
            next_page_token="next-token",
            prev_page_token=None,
        )


def _client() -> TestClient:
    return TestClient(create_app())


def _csrf(client: TestClient) -> dict[str, str]:
    response = client.get("/auth/csrf")
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def test_search_persists_tutorial_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.api.routes.catalog.get_youtube_client", lambda: FakeYoutube())
    client = _client()
    response = client.get("/tutorials/search", params={"q": "blackbird", "kind": "song"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["items"][0]["youtube_video_id"] == "dQw4w9wgGcQ"
    assert body["items"][0]["embed_url"].endswith("/dQw4w9wgGcQ")
    tutorial_id = body["items"][0]["id"]
    fetched = client.get(f"/tutorials/{tutorial_id}")
    assert fetched.status_code == 200
    assert fetched.json()["channel_title"] == "Test Teacher"


def test_youtube_url_is_rejected_as_upload_source() -> None:
    client = _client()
    email = f"user-{uuid4().hex}@example.com"
    registered = client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD},
        headers=_csrf(client),
    )
    assert registered.status_code == 200, registered.text
    response = client.post(
        "/uploads",
        json={
            "filename": "lesson.mp4",
            "content_type": "video/mp4",
            "size_bytes": 1000,
            "rights_attested": True,
            "source_url": "https://www.youtube.com/watch?v=dQw4w9wgGcQ",
        },
        headers=_csrf(client),
    )
    assert response.status_code == 400
    assert "youtube" in response.json()["detail"]


def test_authorized_wav_upload_is_validated(tmp_path: Path) -> None:
    wav = tmp_path / "lesson.wav"
    samples = (0.1 * np.sin(np.linspace(0, 40, 22050))).astype(np.float32)
    sf.write(wav, samples, 22050)
    client = _client()
    email = f"user-{uuid4().hex}@example.com"
    registered = client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD},
        headers=_csrf(client),
    )
    assert registered.status_code == 200, registered.text
    created = client.post(
        "/uploads",
        json={
            "filename": "lesson.wav",
            "content_type": "audio/wav",
            "size_bytes": wav.stat().st_size,
            "rights_attested": True,
        },
        headers=_csrf(client),
    )
    assert created.status_code == 200, created.text
    body = created.json()
    form = dict(body["upload"]["fields"])
    with wav.open("rb") as handle:
        stored = httpx.post(
            body["upload"]["url"],
            data=form,
            files={"file": ("lesson.wav", handle, "audio/wav")},
            timeout=15.0,
        )
    assert stored.status_code in {200, 204}, stored.text
    completed = client.post(f"/uploads/{body['id']}/complete", headers=_csrf(client))
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "ready"
    assert completed.json()["duration_seconds"] > 0


def test_search_without_youtube_key_returns_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.api.routes.catalog.get_youtube_client",
        lambda: HttpYoutubeClient(make_settings(youtube_api_key=None)),
    )
    client = _client()
    response = client.get("/tutorials/search", params={"q": "blackbird", "kind": "song"})
    assert response.status_code == 503
    assert "youtube api key is not configured" in response.json()["detail"]


def test_upload_requires_rights_attestation() -> None:
    client = _client()
    email = f"user-{uuid4().hex}@example.com"
    registered = client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD},
        headers=_csrf(client),
    )
    assert registered.status_code == 200, registered.text
    response = client.post(
        "/uploads",
        json={
            "filename": "lesson.mp4",
            "content_type": "video/mp4",
            "size_bytes": 1000,
            "rights_attested": False,
        },
        headers=_csrf(client),
    )
    assert response.status_code == 400
