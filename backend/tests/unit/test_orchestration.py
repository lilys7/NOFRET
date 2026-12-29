"""end-to-end orchestration with fake model providers and real ffmpeg/librosa."""

from pathlib import Path

import pytest

from app.ai.errors import ProviderUnavailableError
from app.ai.interfaces import (
    NoteEvent,
    NoteTranscription,
    Transcript,
    TranscriptSegment,
)
from app.pipelines.run import AnalysisInputError, Providers, analyze_media
from tests.conftest import make_settings


class FakeTranscriber:
    name, model = "fake_whisper", "fake"

    def transcribe(self, audio_path: Path) -> Transcript:
        segs = [
            TranscriptSegment(id=0, start=0.0, end=0.2, text="We're in drop D."),
            TranscriptSegment(id=1, start=0.2, end=0.25, text="Put your capo on the second fret."),
        ]
        return Transcript(
            provider=self.name, model=self.model, language="en", duration=3.0, segments=segs
        )


class FakeNotes:
    name, model = "fake_pitch", "fake"

    def transcribe_notes(self, audio_path: Path) -> NoteTranscription:
        notes = [
            NoteEvent(start=0.3 + i * 0.6, end=0.8 + i * 0.6, pitch_midi=p, amplitude=0.7)
            for i, p in enumerate([47, 52, 57, 61])
        ]
        return NoteTranscription(provider=self.name, model=self.model, notes=notes)


def _unavailable(name: str):  # type: ignore[no-untyped-def]
    def raise_() -> None:
        raise ProviderUnavailableError(name, f"{name} not installed")

    return raise_


def providers(**overrides) -> Providers:  # type: ignore[no-untyped-def]
    base = dict(
        transcriber=FakeTranscriber,
        llm=lambda: None,
        notes=FakeNotes,
        detector=lambda: None,
    )
    base.update(overrides)
    return Providers(**base)


def test_full_flow_with_fakes(tone_wav: tuple[Path, list[int]]) -> None:
    wav, _ = tone_wav
    ir = analyze_media(wav, make_settings(), providers())
    assert ir.pipelines["speech"].status == "succeeded"
    assert ir.pipelines["audio"].status == "succeeded"
    assert ir.pipelines["vision"].status == "skipped"  # wav has no video
    assert ir.tuning and ir.tuning.name == "drop_d" and ir.tuning.status == "explicit"
    assert ir.capo and ir.capo.fret == 2
    assert ir.arrangement is not None
    assert ir.arrangement.capo == 2
    notes = [n for s in ir.arrangement.sections for m in s.measures for n in m.notes]
    # b2 with drop d and capo 2 -> open 5th string (a2 + 2)
    assert (notes[0].string, notes[0].fret) == (5, 0)
    assert ir.status == "completed_with_warnings"  # llm disabled
    assert ir.ir_schema_version == "0.4.0"
    assert ir.reconciliation is not None
    assert ir.reconciliation.validation.ok
    assert ir.setup_windows
    assert ir.setup_windows[-1].capo == 2


def test_speech_unavailable_does_not_block_audio(tone_wav: tuple[Path, list[int]]) -> None:
    wav, _ = tone_wav
    ir = analyze_media(wav, make_settings(), providers(transcriber=_unavailable("faster_whisper")))
    assert ir.pipelines["speech"].status == "unavailable"
    assert "not installed" in (ir.pipelines["speech"].error or "")
    assert ir.arrangement is not None
    assert ir.tuning and ir.tuning.status == "assumed_default"
    assert ir.status == "completed_with_warnings"


def test_llm_unavailable_keeps_transcript_and_rules(tone_wav: tuple[Path, list[int]]) -> None:
    wav, _ = tone_wav
    ir = analyze_media(wav, make_settings(), providers(llm=_unavailable("ollama")))
    assert ir.pipelines["speech"].status == "succeeded"
    assert ir.transcript is not None
    assert any(i.type == "capo" for i in ir.instructions)
    assert any("rule-based" in w for w in ir.warnings)


def test_both_core_pipelines_failing_fails_analysis(tone_wav: tuple[Path, list[int]]) -> None:
    wav, _ = tone_wav
    ir = analyze_media(
        wav,
        make_settings(),
        providers(transcriber=_unavailable("whisper"), notes=_unavailable("basic_pitch")),
    )
    assert ir.status == "failed" and ir.arrangement is None


def test_crashing_pipeline_is_recorded(tone_wav: tuple[Path, list[int]]) -> None:
    class Boom:
        name, model = "boom", "x"

        def transcribe_notes(self, audio_path: Path) -> NoteTranscription:
            raise RuntimeError("unexpected")

    wav, _ = tone_wav
    ir = analyze_media(wav, make_settings(), providers(notes=Boom))
    assert ir.pipelines["audio"].status == "failed"
    assert "RuntimeError" in (ir.pipelines["audio"].error or "")
    assert ir.status == "completed_with_warnings"


def test_rejects_non_media(tmp_path: Path) -> None:
    bad = tmp_path / "not_media.mp4"
    bad.write_text("this is not a video")
    with pytest.raises(AnalysisInputError):
        analyze_media(bad, make_settings(), providers())


def test_rejects_too_long(tone_wav: tuple[Path, list[int]]) -> None:
    wav, _ = tone_wav
    with pytest.raises(AnalysisInputError, match="limit"):
        analyze_media(wav, make_settings(max_media_duration_seconds=1), providers())
