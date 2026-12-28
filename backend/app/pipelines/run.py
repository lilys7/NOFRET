"""orchestrates one analysis: preprocess, run pipelines independently, reconcile.

a failing pipeline is recorded and the others continue. the analysis fails only when
neither speech nor audio produced output.
"""

import logging
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.ai import registry
from app.ai.errors import ProviderError, ProviderUnavailableError
from app.ai.interfaces import JsonLLM, NoteTranscriber, ObjectDetector, SpeechTranscriber
from app.core.config import Settings
from app.media.ffmpeg import MediaError, extract_audio, probe
from app.pipelines import reconcile
from app.pipelines.audio.analysis import AudioResult, analyze_audio
from app.pipelines.ir import AnalysisIR, PipelineRun
from app.pipelines.setup import build_setup_timeline, summarize_setup
from app.pipelines.speech.extractor import extract_with_llm
from app.pipelines.speech.rules import extract_rule_based
from app.pipelines.vision.pipeline import analyze_video

logger = logging.getLogger(__name__)


class AnalysisInputError(Exception):
    pass


@dataclass
class Providers:
    """lazily-built providers so a missing optional model only affects its own pipeline."""

    transcriber: Callable[[], SpeechTranscriber]
    llm: Callable[[], JsonLLM | None]
    notes: Callable[[], NoteTranscriber]
    detector: Callable[[], ObjectDetector | None]

    @classmethod
    def from_settings(cls, settings: Settings) -> "Providers":
        return cls(
            transcriber=lambda: registry.get_transcriber(settings),
            llm=lambda: registry.get_llm(settings),
            notes=lambda: registry.get_note_transcriber(settings),
            detector=lambda: registry.get_detector(settings),
        )


def _fail(run: PipelineRun, exc: Exception) -> None:
    """record a pipeline failure without aborting the other pipelines."""
    run.status = "unavailable" if isinstance(exc, ProviderUnavailableError) else "failed"
    run.error = str(exc)[:1000]
    if isinstance(exc, (ProviderError, MediaError)):
        logger.warning("%s pipeline %s: %s", run.name, run.status, run.error)
    else:
        logger.exception("%s pipeline crashed", run.name)
        run.error = f"internal error: {type(exc).__name__}: {run.error}"


def _run_speech(ir: AnalysisIR, wav: Path, providers: Providers, settings: Settings) -> None:
    run = ir.pipelines["speech"]
    run.status = "running"
    started = time.monotonic()
    try:
        transcriber = providers.transcriber()
        run.provider, run.model = transcriber.name, transcriber.model
        ir.transcript = transcriber.transcribe(wav)
        ir.instructions.extend(extract_rule_based(ir.transcript))
        # the transcript and rule-based results are kept even if llm extraction fails
        try:
            llm = providers.llm()
            if llm is None:
                run.notes.append("llm extraction disabled (LLM_PROVIDER=none)")
            else:
                outcome = extract_with_llm(
                    ir.transcript,
                    llm,
                    max_chars=settings.llm_chunk_max_chars,
                    max_retries=settings.llm_max_retries,
                    prefilter=settings.llm_prefilter,
                )
                run.notes.append(
                    f"llm input: {outcome.segments_sent} of {outcome.segments_total} segments "
                    "(musically relevant only)"
                    if settings.llm_prefilter
                    else f"llm input: all {outcome.segments_total} segments"
                )
                ir.instructions.extend(outcome.instructions)
                ir.rejected_extractions.extend(outcome.rejected)
                run.notes.append(f"llm extraction: {llm.name}/{llm.model}")
                if outcome.failed_chunks:
                    ir.warnings.append(
                        f"llm extraction failed for {len(outcome.failed_chunks)} transcript "
                        "chunk(s); instructions in those parts are missing: "
                        + "; ".join(outcome.failed_chunks)
                    )
        except ProviderError as exc:
            run.notes.append(f"llm extraction did not run: {exc}")
            ir.warnings.append(
                "only rule-based tuning/capo extraction ran; chords, fingerings and sections "
                f"were not extracted ({exc.message})"
            )
        run.status = "succeeded"
    except Exception as exc:
        _fail(run, exc)
    finally:
        run.duration_seconds = round(time.monotonic() - started, 2)


def _run_audio(
    ir: AnalysisIR, wav: Path, providers: Providers, settings: Settings
) -> AudioResult | None:
    run = ir.pipelines["audio"]
    run.status = "running"
    started = time.monotonic()
    try:
        model = providers.notes()
        run.provider, run.model = model.name, model.model
        result = analyze_audio(
            wav,
            model,
            settings.audio_sample_rate,
            chunk_seconds=settings.audio_chunk_seconds,
            overlap_seconds=settings.audio_chunk_overlap_seconds,
        )
        ir.notes, ir.tempo_bpm, ir.beat_times, ir.chords = (
            result.notes,
            result.tempo_bpm,
            result.beat_times,
            result.chords,
        )
        run.status = "succeeded"
        return result
    except Exception as exc:
        _fail(run, exc)
        return None
    finally:
        run.duration_seconds = round(time.monotonic() - started, 2)


def _run_vision(ir: AnalysisIR, media: Path, providers: Providers, settings: Settings) -> None:
    run = ir.pipelines["vision"]
    if not ir.media.has_video:
        run.status = "skipped"
        run.notes.append("media has no video stream")
        return
    run.status = "running"
    started = time.monotonic()
    try:
        detector = providers.detector()
        if detector is None:
            run.status = "skipped"
            run.notes.append("vision disabled (VISION_PROVIDER=none)")
            return
        run.provider, run.model = detector.name, detector.model
        class_names = [n.strip() for n in settings.vision_class_names.split(",") if n.strip()]
        ir.vision_frames = analyze_video(
            media,
            detector,
            interval_seconds=settings.vision_frame_interval_seconds,
            max_frames=settings.vision_max_frames_per_analysis,
            class_names=class_names,
        )
        run.status = "succeeded"
        run.notes.append(
            f"{len(ir.vision_frames)} frames; geometry and finger maps stay uncertain; "
            "not used for tab"
        )
        if any(not frame.capo.available for frame in ir.vision_frames):
            run.notes.append("capo class is unavailable; capo was not inferred from vision")
    except Exception as exc:
        _fail(run, exc)
    finally:
        run.duration_seconds = round(time.monotonic() - started, 2)


def analyze_media(
    media_path: Path,
    settings: Settings,
    providers: Providers | None = None,
    *,
    run_speech: bool = True,
    run_audio: bool = True,
    run_vision: bool = True,
) -> AnalysisIR:
    providers = providers or Providers.from_settings(settings)
    try:
        info = probe(media_path)
    except MediaError as exc:
        raise AnalysisInputError(str(exc)) from exc
    if not info.has_audio:
        raise AnalysisInputError("media has no audio stream")
    if info.duration > settings.max_media_duration_seconds:
        raise AnalysisInputError(
            f"media is {info.duration:.0f}s; the limit is {settings.max_media_duration_seconds}s"
        )

    ir = AnalysisIR(
        media=info,
        pipelines={n: PipelineRun(name=n) for n in ("speech", "audio", "vision")},
    )
    with tempfile.TemporaryDirectory(prefix="nofret-") as tmp:
        wav = extract_audio(media_path, Path(tmp) / "audio.wav", settings.audio_sample_rate)
        if run_speech:
            _run_speech(ir, wav, providers, settings)
        else:
            ir.pipelines["speech"].status = "skipped"
        audio = _run_audio(ir, wav, providers, settings) if run_audio else None
        if not run_audio:
            ir.pipelines["audio"].status = "skipped"
        if run_vision:
            _run_vision(ir, media_path, providers, settings)
        else:
            ir.pipelines["vision"].status = "skipped"

    _reconcile(ir, audio)
    return ir


def _reconcile(ir: AnalysisIR, audio: AudioResult | None) -> None:
    speech_ok = ir.pipelines["speech"].status == "succeeded"
    audio_ok = ir.pipelines["audio"].status == "succeeded"
    if not speech_ok and not audio_ok:
        ir.status = "failed"
        ir.warnings.append("neither speech nor audio analysis produced results")
        return

    duration = audio.duration if audio is not None else ir.media.duration
    ir.setup_windows, setup_conflicts = build_setup_timeline(ir.instructions, duration)
    ir.tuning, tuning, ir.capo = summarize_setup(ir.setup_windows, ir.instructions)
    ir.conflicts.extend(setup_conflicts)
    if ir.tuning.status == "assumed_default":
        ir.warnings.append("no tuning was stated; standard tuning is assumed")
    if ir.capo.status == "not_stated":
        ir.warnings.append("no capo was mentioned; frets are computed without a capo")
    if len({(w.tuning_name, w.capo) for w in ir.setup_windows}) > 1:
        ir.warnings.append(
            "tuning or capo changes during this recording; each stretch follows the last "
            "caught statement"
        )
    for name, run in ir.pipelines.items():
        if run.status not in ("succeeded", "skipped"):
            ir.warnings.append(f"{name} pipeline {run.status}: {run.error}")

    if audio_ok and audio is not None:
        ir.conflicts.extend(
            reconcile.audio_range_conflicts_for_timeline(ir.notes, ir.setup_windows)
        )
        ir.conflicts.extend(
            reconcile.chord_conflicts(
                ir.instructions, ir.chords, ir.capo.fret, windows=ir.setup_windows
            )
        )
        spans = [(s.start, s.end) for s in ir.transcript.segments] if ir.transcript else []
        ir.arrangement = reconcile.build_tab(
            notes=ir.notes,
            instructions=ir.instructions,
            tuning=tuning,
            capo=ir.capo.fret,
            beat_times=ir.beat_times,
            tempo_bpm=ir.tempo_bpm,
            duration=audio.duration,
            audio_chords=ir.chords,
            speech_spans=spans,
            warnings=["confidence values are uncalibrated model scores"],
            windows=ir.setup_windows,
        )
    else:
        ir.warnings.append("no tab generated: audio analysis did not succeed")

    all_ok = all(r.status == "succeeded" for r in ir.pipelines.values())
    ir.status = (
        "completed"
        if all_ok and not ir.conflicts and not ir.warnings
        else "completed_with_warnings"
    )
