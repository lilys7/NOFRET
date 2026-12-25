"""real local model tests. no api keys, no external network (see conftest).

run with: uv run pytest -m local_models
models must already be downloaded (`uv run nofret models pull`, `ollama pull <model>`).
"""

import os
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.ai.errors import ProviderUnavailableError
from app.ai.providers.basic_pitch_notes import BasicPitchTranscriber
from app.ai.providers.faster_whisper_transcriber import FasterWhisperTranscriber
from app.ai.providers.ollama_llm import OllamaLLM
from app.pipelines.run import analyze_media
from app.pipelines.speech.extractor import extract_with_llm
from tests.conftest import guitar_tone, has_say, make_settings, midi_hz, synth_speech

pytestmark = pytest.mark.local_models

WHISPER_MODEL = os.environ.get("NOFRET_TEST_WHISPER_MODEL", "base.en")
OLLAMA_MODEL = os.environ.get("NOFRET_TEST_OLLAMA_MODEL", "qwen2.5:3b-instruct")
SPEECH = (
    "We're tuning to drop D. Put your capo on the second fret. "
    "The intro starts with a D chord. Keep your index finger on the third string, second fret."
)


def _whisper() -> FasterWhisperTranscriber:
    t = FasterWhisperTranscriber(WHISPER_MODEL, allow_download=False)
    try:
        t.load()
    except ProviderUnavailableError as exc:
        pytest.skip(f"whisper model not downloaded: {exc.message}")
    return t


def _ollama() -> OllamaLLM:
    llm = OllamaLLM(OLLAMA_MODEL)
    try:
        llm.check_available()
    except ProviderUnavailableError as exc:
        pytest.skip(f"ollama not ready: {exc.message}")
    return llm


@pytest.fixture
def spoken_lesson(tmp_path: Path) -> Path:
    """speech followed by four plucked notes (b2 e3 a3 c#4), like a talk-then-play tutorial."""
    if not has_say():
        pytest.skip("macos `say` is needed to synthesize speech locally")
    sr = 22050
    speech_wav = synth_speech(SPEECH, tmp_path / "speech.wav", sr)
    speech, _ = sf.read(speech_wav, dtype="float32")
    notes = np.concatenate([guitar_tone(midi_hz(p), 0.7, sr) for p in (47, 52, 57, 61)])
    audio = np.concatenate([speech, np.zeros(sr // 2, dtype=np.float32), notes * 0.5])
    path = tmp_path / "lesson.wav"
    sf.write(path, audio, sr)
    return path


def test_faster_whisper_transcribes_with_timestamps(spoken_lesson: Path) -> None:
    transcript = _whisper().transcribe(spoken_lesson)
    text = " ".join(s.text for s in transcript.segments).lower()
    assert "capo" in text and "second fret" in text
    for seg in transcript.segments:
        assert 0 <= seg.start < seg.end
        assert seg.words, "word timestamps expected"
    assert transcript.provider == "faster_whisper"


def test_basic_pitch_detects_known_notes(tone_wav: tuple[Path, list[int]]) -> None:
    wav, expected = tone_wav
    notes = BasicPitchTranscriber().transcribe_notes(wav).notes
    detected = {n.pitch_midi for n in notes if n.amplitude > 0.2}
    for pitch in expected:
        assert pitch in detected, f"missing midi {pitch}; detected {sorted(detected)}"
    onsets = sorted(n.start for n in notes if n.pitch_midi in expected)
    assert onsets[0] == pytest.approx(0.25, abs=0.1)


@pytest.mark.ollama
def test_ollama_extraction_from_real_transcript(spoken_lesson: Path) -> None:
    transcript = _whisper().transcribe(spoken_lesson)
    outcome = extract_with_llm(transcript, _ollama())
    types = {i.type for i in outcome.instructions}
    # small local models vary; require at least one grounded instruction and no ungrounded ones
    assert outcome.instructions, f"nothing extracted; rejected: {outcome.rejected}"
    assert types & {"tuning", "capo", "chord", "finger_placement"}
    by_id = {s.id: s for s in transcript.segments}
    for inst in outcome.instructions:
        assert inst.t_start == by_id[inst.segment_id].start
        assert inst.extractor_model == OLLAMA_MODEL


def test_full_local_pipeline_without_llm(spoken_lesson: Path) -> None:
    _whisper()
    settings = make_settings(
        whisper_model=WHISPER_MODEL, whisper_allow_download=False, llm_provider="none"
    )
    ir = analyze_media(spoken_lesson, settings)
    assert ir.pipelines["speech"].status == "succeeded"
    assert ir.pipelines["audio"].status == "succeeded"
    assert ir.tuning and ir.tuning.name == "drop_d"
    assert ir.capo and ir.capo.fret == 2
    assert ir.arrangement is not None
    played = [
        n
        for s in ir.arrangement.sections
        for m in s.measures
        for n in m.notes
        if n.start > ir.transcript.segments[-1].end  # type: ignore[union-attr]
    ]
    assert {n.pitch_midi for n in played} >= {47, 52, 57, 61}


@pytest.mark.ollama
def test_full_local_pipeline_with_ollama(spoken_lesson: Path) -> None:
    _whisper()
    _ollama()
    settings = make_settings(
        whisper_model=WHISPER_MODEL, whisper_allow_download=False, ollama_model=OLLAMA_MODEL
    )
    ir = analyze_media(spoken_lesson, settings)
    assert ir.pipelines["speech"].status == "succeeded"
    assert any(i.method == "llm" for i in ir.instructions)
    assert ir.arrangement is not None
