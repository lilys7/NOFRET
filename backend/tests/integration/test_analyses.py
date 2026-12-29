"""speech analysis ownership, persistence, and youtube rejection."""

import shutil
import subprocess
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import numpy as np
import pytest
import redis
import soundfile as sf
from fastapi.testclient import TestClient

from app.ai.interfaces import Detection, NoteEvent, NoteTranscription, Transcript, TranscriptSegment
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


class FakeNotes:
    name = "fake"
    model = "fake-pitch"

    def transcribe_notes(self, audio_path: Path) -> NoteTranscription:
        return NoteTranscription(
            provider=self.name,
            model=self.model,
            notes=[
                NoteEvent(start=0.1, end=0.4, pitch_midi=45, amplitude=0.8),
                NoteEvent(start=0.5, end=0.8, pitch_midi=52, amplitude=0.7),
                NoteEvent(start=0.9, end=1.2, pitch_midi=45, amplitude=0.8),
                NoteEvent(start=1.3, end=1.6, pitch_midi=52, amplitude=0.7),
            ],
        )


class FakeDetector:
    name = "fake"
    model = "fake-vision"

    def detect(self, image_bgr: object) -> list[Detection]:
        return [
            Detection(class_name="fretboard", confidence=0.95, bbox=(80, 140, 560, 220)),
            Detection(class_name="fret", confidence=0.9, bbox=(120, 140, 128, 220)),
            Detection(class_name="fret", confidence=0.9, bbox=(180, 140, 188, 220)),
            Detection(class_name="fret", confidence=0.9, bbox=(240, 140, 248, 220)),
            Detection(class_name="fret", confidence=0.9, bbox=(300, 140, 308, 220)),
            Detection(class_name="finger", confidence=0.8, bbox=(200, 165, 220, 185)),
        ]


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


def _upload_media(client: TestClient, path: Path, *, filename: str, content_type: str) -> str:
    created = client.post(
        "/uploads",
        json={
            "filename": filename,
            "content_type": content_type,
            "size_bytes": path.stat().st_size,
            "rights_attested": True,
        },
        headers=_csrf(client),
    )
    assert created.status_code == 200, created.text
    body = created.json()
    form = dict(body["upload"]["fields"])
    with path.open("rb") as handle:
        stored = httpx.post(
            body["upload"]["url"],
            data=form,
            files={"file": (filename, handle, content_type)},
            timeout=15.0,
        )
    assert stored.status_code in {200, 204}, stored.text
    completed = client.post(f"/uploads/{body['id']}/complete", headers=_csrf(client))
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "ready"
    return str(body["id"])


def _upload_wav(client: TestClient, wav: Path) -> str:
    return _upload_media(client, wav, filename="lesson.wav", content_type="audio/wav")


def _run_inline(monkeypatch: pytest.MonkeyPatch, *, detector: FakeDetector | None = None) -> None:
    def apply_async(args: list[str] | None = None, **_kwargs: object) -> object:
        assert args is not None
        run_speech_analysis(
            UUID(args[0]),
            transcriber_factory=lambda _settings: FakeTranscriber(),
            llm_factory=lambda _settings: FakeLLM(),
            notes_factory=lambda _settings: FakeNotes(),
            detector_factory=(lambda _settings: detector) if detector is not None else None,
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
    audio = client.get(f"/analyses/{analysis_id}/audio")
    assert audio.status_code == 200, audio.text
    pitches = {item["pitch_midi"] for item in audio.json()["notes"]}
    assert pitches >= {45, 52}
    setup = client.get(f"/analyses/{analysis_id}/setup")
    assert setup.status_code == 200, setup.text
    assert setup.json()["tuning_name"] == "open_d"
    assert setup.json()["capo"] == 2
    assert setup.json()["windows"]
    pipelines = {item["name"]: item["status"] for item in body["pipelines"]}
    assert pipelines["audio"] == "succeeded"
    assert pipelines["vision"] == "skipped"
    vision = client.get(f"/analyses/{analysis_id}/vision")
    assert vision.status_code == 200, vision.text
    assert vision.json()["frames"] == []
    assert vision.json()["suitable_for_tab"] is False
    reconciliation = client.get(f"/analyses/{analysis_id}/reconciliation")
    assert reconciliation.status_code == 200, reconciliation.text
    body_recon = reconciliation.json()
    assert body_recon["arrangement_stored"] is True
    assert body_recon["validation_ok"] is True
    assert body_recon["vision_used_for_ranking"] is False
    assert body_recon["confidence_calibrated"] is False
    refreshed = client.get(f"/analyses/{analysis_id}").json()
    pipelines = {item["name"]: item["status"] for item in refreshed["pipelines"]}
    assert pipelines["reconcile"] == "succeeded"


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
    hidden_audio = stranger.get(f"/analyses/{analysis_id}/audio")
    assert hidden_audio.status_code == 404
    hidden_setup = stranger.get(f"/analyses/{analysis_id}/setup")
    assert hidden_setup.status_code == 404
    hidden_vision = stranger.get(f"/analyses/{analysis_id}/vision")
    assert hidden_vision.status_code == 404
    hidden_reconciliation = stranger.get(f"/analyses/{analysis_id}/reconciliation")
    assert hidden_reconciliation.status_code == 404


def _make_lesson_mp4(tmp_path: Path) -> Path:
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is required to build a video fixture")
    wav = tmp_path / "lesson.wav"
    samples = (0.1 * np.sin(np.linspace(0, 40, 22050))).astype(np.float32)
    sf.write(wav, samples, 22050)
    mp4 = tmp_path / "lesson.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=gray:s=640x360:d=1.2",
            "-i",
            str(wav),
            "-shortest",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(mp4),
        ],
        check=True,
    )
    return mp4


def test_video_analysis_persists_uncertain_vision_observations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mp4 = _make_lesson_mp4(tmp_path)
    _run_inline(monkeypatch, detector=FakeDetector())
    client = _client()
    _register(client)
    upload_id = _upload_media(client, mp4, filename="lesson.mp4", content_type="video/mp4")
    created = client.post(
        "/analyses",
        json={"media_asset_id": upload_id},
        headers=_csrf(client),
    )
    assert created.status_code == 200, created.text
    analysis_id = created.json()["id"]
    body = client.get(f"/analyses/{analysis_id}").json()
    pipelines = {item["name"]: item["status"] for item in body["pipelines"]}
    assert pipelines["vision"] == "succeeded"
    vision = client.get(f"/analyses/{analysis_id}/vision")
    assert vision.status_code == 200, vision.text
    payload = vision.json()
    assert payload["suitable_for_tab"] is False
    assert payload["frames"]
    frame = payload["frames"][0]["payload"]
    assert frame["suitable_for_tab"] is False
    assert frame["capo"]["available"] is False
    assert frame["geometry"]["status"] == "ok"
    assert frame["fingers"]
    assert frame["fingers"][0]["string_number"] is None
    reconciliation = client.get(f"/analyses/{analysis_id}/reconciliation")
    assert reconciliation.status_code == 200, reconciliation.text
    assert reconciliation.json()["vision_used_for_ranking"] is False
    assert any(
        "not used to choose frets" in item["reason"]
        for item in reconciliation.json()["missing_evidence"]
    )
