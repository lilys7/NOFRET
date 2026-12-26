"""speech analysis ownership, persistence, and youtube rejection."""

from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import numpy as np
import pytest
import redis
import soundfile as sf
from fastapi.testclient import TestClient

from app.ai.interfaces import Transcript, TranscriptSegment
from app.core.config import get_settings
from app.main import create_app
from app.services.speech_job import run_speech_analysis

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def clear_rate_limits() -> None:
    client = redis.Redis.from_url(get_settings().redis_url, decode_responses=True)
    keys = list(client.scan_iter("ratelimit:*"))
    if keys:
        client.delete(*keys)
    client.close()


class FakeTranscriber:
    name = "fake"
    model = "fake-whisper"

    def transcribe(self, audio_path: Path) -> Transcript:
        return Transcript(
            provider=self.name,
            model=self.model,
            language="en",
            duration=2.0,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0.0,
                    end=2.0,
                    text="This lesson is in open D tuning with a capo on the second fret.",
                )
            ],
        )


class FakeLLM:
    name = "fake"
    model = "fake-llm"

    def complete_json(self, *, system: str, prompt: str, json_schema: dict[str, Any]) -> str:
        return (
            '{"instructions":[{"type":"chord","segment_id":0,'
            '"evidence":"play a secret invented chord","explicit":true,"chord":"C"}]}'
        )


def _client() -> TestClient:
    return TestClient(create_app())


def _csrf(client: TestClient) -> dict[str, str]:
    response = client.get("/auth/csrf")
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def _register(client: TestClient) -> None:
    email = f"user-{uuid4().hex}@example.com"
    registered = client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD},
        headers=_csrf(client),
    )
    assert registered.status_code == 200, registered.text


def _upload_wav(client: TestClient, wav: Path) -> str:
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
    return str(body["id"])


def _run_inline(monkeypatch: pytest.MonkeyPatch) -> None:
    def apply_async(args: list[str] | None = None, **_kwargs: object) -> object:
        assert args is not None
        run_speech_analysis(
            UUID(args[0]),
            transcriber_factory=lambda _settings: FakeTranscriber(),
            llm_factory=lambda _settings: FakeLLM(),
        )

        class Result:
            id = "test-task"

        return Result()

    monkeypatch.setattr("app.workers.tasks.run_speech_analysis_task.apply_async", apply_async)


def test_youtube_url_is_rejected_as_analysis_source() -> None:
    client = _client()
    _register(client)
    response = client.post(
        "/analyses",
        json={
            "media_asset_id": str(uuid4()),
            "source_url": "https://youtu.be/dQw4w9wgGcQ",
        },
        headers=_csrf(client),
    )
    assert response.status_code == 400
    assert "youtube" in response.json()["detail"]


def test_analysis_requires_a_ready_upload() -> None:
    client = _client()
    _register(client)
    response = client.post(
        "/analyses",
        json={"media_asset_id": str(uuid4())},
        headers=_csrf(client),
    )
    assert response.status_code == 404


def test_speech_analysis_persists_transcript_and_grounded_instructions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wav = tmp_path / "lesson.wav"
    samples = (0.1 * np.sin(np.linspace(0, 40, 22050))).astype(np.float32)
    sf.write(wav, samples, 22050)
    _run_inline(monkeypatch)
    client = _client()
    _register(client)
    upload_id = _upload_wav(client, wav)
    created = client.post(
        "/analyses",
        json={"media_asset_id": upload_id},
        headers=_csrf(client),
    )
    assert created.status_code == 200, created.text
    analysis_id = created.json()["id"]
    fetched = client.get(f"/analyses/{analysis_id}")
    assert fetched.status_code == 200, fetched.text
    body = fetched.json()
    assert body["status"] in {"completed", "completed_with_warnings"}
    transcript = client.get(f"/analyses/{analysis_id}/transcript")
    assert transcript.status_code == 200, transcript.text
    assert "open D tuning" in transcript.json()["segments"][0]["text"]
    instructions = client.get(f"/analyses/{analysis_id}/instructions")
    assert instructions.status_code == 200, instructions.text
    types = {item["type"] for item in instructions.json()["items"]}
    assert "tuning" in types
    assert "capo" in types
    assert instructions.json()["rejected_extractions"]


def test_other_user_cannot_read_an_analysis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wav = tmp_path / "lesson.wav"
    samples = (0.1 * np.sin(np.linspace(0, 40, 22050))).astype(np.float32)
    sf.write(wav, samples, 22050)
    _run_inline(monkeypatch)
    owner = _client()
    _register(owner)
    upload_id = _upload_wav(owner, wav)
    created = owner.post(
        "/analyses",
        json={"media_asset_id": upload_id},
        headers=_csrf(owner),
    )
    assert created.status_code == 200, created.text
    analysis_id = created.json()["id"]

    stranger = _client()
    _register(stranger)
    hidden = stranger.get(f"/analyses/{analysis_id}")
    assert hidden.status_code == 404
