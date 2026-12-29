"""run speech transcription, instruction extraction, audio analysis, and optional vision."""

from __future__ import annotations

import logging
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.ai import registry
from app.ai.errors import ProviderError, ProviderUnavailableError
from app.ai.interfaces import (
    JsonLLM,
    NoteEvent,
    NoteTranscriber,
    ObjectDetector,
    SpeechTranscriber,
)
from app.core.config import Settings, get_settings
from app.db.base import utcnow
from app.db.sync_session import sync_session
from app.integrations import storage
from app.media.ffmpeg import MediaError, extract_audio, probe
from app.models import (
    Analysis,
    AnalysisJob,
    AudioNoteEvent,
    ChordEvent,
    MediaAsset,
    MusicalObservation,
    PipelineRun,
    ReconciliationRecord,
    TranscriptSegment,
    UserCorrection,
    VisionObservation,
)
from app.pipelines.audio.analysis import analyze_audio
from app.pipelines.ir import IR_SCHEMA_VERSION, ChordEstimate, Instruction, VisionFrame
from app.pipelines.reconciliation.engine import reconcile
from app.pipelines.reconciliation.load import (
    correction_from_row,
    instruction_from_payload,
    vision_frame_from_payload,
)
from app.pipelines.speech.extractor import extract_with_llm
from app.pipelines.speech.rules import extract_rule_based
from app.pipelines.vision.pipeline import analyze_video

logger = logging.getLogger(__name__)

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"queued", "failed", "cancelled"},
    "queued": {"preprocessing", "failed", "cancelled"},
    "preprocessing": {"analyzing", "failed", "cancelled"},
    "analyzing": {"completed", "completed_with_warnings", "failed", "cancelled"},
    "completed": set(),
    "completed_with_warnings": set(),
    "failed": set(),
    "cancelled": set(),
}

TERMINAL_STATUSES = {"completed", "completed_with_warnings", "failed", "cancelled"}
SPEECH_SAMPLE_RATE = 16000


class InvalidTransitionError(Exception):
    pass


def transition(analysis: Analysis, new_status: str) -> None:
    allowed = ALLOWED_TRANSITIONS.get(analysis.status, set())
    if new_status not in allowed:
        raise InvalidTransitionError(f"cannot move analysis from {analysis.status} to {new_status}")
    analysis.status = new_status


def _pipeline(analysis: Analysis, name: str) -> PipelineRun:
    runs: list[PipelineRun] = list(analysis.pipeline_runs)
    for run in runs:
        if run.name == name:
            return run
    raise RuntimeError(f"missing pipeline run: {name}")


def _job(analysis: Analysis) -> AnalysisJob | None:
    return analysis.jobs[0] if analysis.jobs else None


def _fail(session: Session, analysis: Analysis, message: str, pipeline: str | None = None) -> None:
    if analysis.status not in TERMINAL_STATUSES:
        if "failed" in ALLOWED_TRANSITIONS.get(analysis.status, set()):
            transition(analysis, "failed")
        else:
            analysis.status = "failed"
    analysis.error = message[:1000]
    analysis.finished_at = utcnow()
    if pipeline:
        run = _pipeline(analysis, pipeline)
        run.status = "failed"
        run.error = message[:1000]
    job = _job(analysis)
    if job is not None:
        job.status = "failed"
    session.add(analysis)


def _record_pipeline_error(run: PipelineRun, exc: Exception) -> str:
    message = exc.message if isinstance(exc, ProviderError) else str(exc)
    run.status = "unavailable" if isinstance(exc, ProviderUnavailableError) else "failed"
    run.error = message[:1000]
    return message


def _run_speech(
    session: Session,
    analysis: Analysis,
    wav_path: Path,
    cfg: Settings,
    make_transcriber: Callable[[Settings], SpeechTranscriber],
    make_llm: Callable[[Settings], JsonLLM | None],
    warnings: list[str],
    rejected: list[str],
) -> bool:
    speech = _pipeline(analysis, "speech")
    speech.status = "running"
    session.flush()
    started = time.monotonic()
    try:
        transcriber = make_transcriber(cfg)
        speech.provider = transcriber.name
        speech.model = transcriber.model
        analysis.speech_provider = transcriber.name
        analysis.speech_model = transcriber.model
        transcript = transcriber.transcribe(wav_path)
        for segment in transcript.segments:
            session.add(
                TranscriptSegment(
                    analysis_id=analysis.id,
                    segment_index=segment.id,
                    start_seconds=segment.start,
                    end_seconds=segment.end,
                    text=segment.text,
                    avg_logprob=segment.avg_logprob,
                    no_speech_prob=segment.no_speech_prob,
                    words=[word.model_dump() for word in segment.words],
                    model_name=transcript.provider,
                    model_version=transcript.model,
                    ir_schema_version=IR_SCHEMA_VERSION,
                )
            )
        instructions = extract_rule_based(transcript)
        speech.notes = list(speech.notes or [])
        try:
            llm = make_llm(cfg)
            if llm is None:
                analysis.llm_provider = "none"
                speech.notes.append("llm extraction disabled (LLM_PROVIDER=none)")
                warnings.append(
                    "only rule-based tuning and capo extraction ran; "
                    "chords, fingerings and sections were not extracted"
                )
            else:
                analysis.llm_provider = llm.name
                analysis.llm_model = llm.model
                outcome = extract_with_llm(
                    transcript,
                    llm,
                    max_chars=cfg.llm_chunk_max_chars,
                    max_retries=cfg.llm_max_retries,
                    prefilter=cfg.llm_prefilter,
                )
                instructions.extend(outcome.instructions)
                rejected.extend(outcome.rejected)
                speech.notes.append(f"llm extraction: {llm.name}/{llm.model}")
                if outcome.failed_chunks:
                    warnings.append(
                        "llm extraction failed for "
                        f"{len(outcome.failed_chunks)} transcript chunk(s)"
                    )
        except ProviderUnavailableError as exc:
            speech.notes.append(f"llm extraction did not run: {exc.message}")
            warnings.append(
                "only rule-based tuning and capo extraction ran; "
                f"chords, fingerings and sections were not extracted ({exc.message})"
            )
        except ProviderError as exc:
            speech.notes.append(f"llm extraction did not run: {exc.message}")
            warnings.append(
                "only rule-based tuning and capo extraction ran; "
                f"chords, fingerings and sections were not extracted ({exc.message})"
            )

        for instruction in instructions:
            session.add(
                MusicalObservation(
                    analysis_id=analysis.id,
                    observation_key=instruction.id,
                    type=instruction.type,
                    source=instruction.source,
                    method=instruction.method,
                    extractor_model=instruction.extractor_model,
                    segment_index=instruction.segment_id,
                    t_start=instruction.t_start,
                    t_end=instruction.t_end,
                    evidence=instruction.evidence,
                    payload=instruction.model_dump(),
                    model_name=instruction.method,
                    model_version=instruction.extractor_model,
                    ir_schema_version=IR_SCHEMA_VERSION,
                )
            )
        speech.status = "succeeded"
        speech.duration_seconds = round(time.monotonic() - started, 2)
        return True
    except Exception as exc:
        message = _record_pipeline_error(speech, exc)
        speech.duration_seconds = round(time.monotonic() - started, 2)
        warnings.append(f"speech pipeline {speech.status}: {message}")
        if not isinstance(exc, (ProviderError, MediaError)):
            logger.exception("speech analysis %s crashed", analysis.id)
        return False


def _run_audio(
    session: Session,
    analysis: Analysis,
    wav_path: Path,
    cfg: Settings,
    make_notes: Callable[[Settings], NoteTranscriber],
    warnings: list[str],
) -> bool:
    audio = _pipeline(analysis, "audio")
    audio.status = "running"
    session.flush()
    started = time.monotonic()
    try:
        model = make_notes(cfg)
        audio.provider = model.name
        audio.model = model.model
        analysis.audio_provider = model.name
        analysis.audio_model = model.model
        result = analyze_audio(
            wav_path,
            model,
            cfg.audio_sample_rate,
            chunk_seconds=cfg.audio_chunk_seconds,
            overlap_seconds=cfg.audio_chunk_overlap_seconds,
        )
        for note in result.notes:
            session.add(
                AudioNoteEvent(
                    analysis_id=analysis.id,
                    start_seconds=note.start,
                    end_seconds=note.end,
                    pitch_midi=note.pitch_midi,
                    amplitude=note.amplitude,
                    model_name=model.name,
                    model_version=model.model,
                    ir_schema_version=IR_SCHEMA_VERSION,
                )
            )
        for chord in result.chords:
            session.add(
                ChordEvent(
                    analysis_id=analysis.id,
                    start_seconds=chord.start,
                    end_seconds=chord.end,
                    label=chord.label,
                    score=chord.score,
                    model_name="librosa",
                    model_version="chroma_cqt",
                    ir_schema_version=IR_SCHEMA_VERSION,
                )
            )
        analysis.tempo_bpm = result.tempo_bpm
        analysis.beat_times = result.beat_times
        analysis.onset_times = result.onset_times
        analysis.repeated_patterns = [pattern.model_dump() for pattern in result.patterns]
        audio.notes = [
            f"{len(result.notes)} notes",
            f"{len(result.chords)} chord estimates",
            f"{len(result.patterns)} repeated patterns",
        ]
        audio.status = "succeeded"
        audio.duration_seconds = round(time.monotonic() - started, 2)
        warnings.append(
            "basic pitch can mistake instructor speech for guitar notes; "
            "confidence values are uncalibrated"
        )
        return True
    except Exception as exc:
        message = _record_pipeline_error(audio, exc)
        audio.duration_seconds = round(time.monotonic() - started, 2)
        warnings.append(f"audio pipeline {audio.status}: {message}")
        if not isinstance(exc, (ProviderError, MediaError)):
            logger.exception("audio analysis %s crashed", analysis.id)
        return False


def _run_vision(
    session: Session,
    analysis: Analysis,
    media_path: Path,
    has_video: bool,
    cfg: Settings,
    make_detector: Callable[[Settings], ObjectDetector | None],
    warnings: list[str],
) -> None:
    vision = _pipeline(analysis, "vision")
    if not has_video:
        vision.status = "skipped"
        vision.notes = ["media has no video stream"]
        return
    vision.status = "running"
    session.flush()
    started = time.monotonic()
    try:
        detector = make_detector(cfg)
        if detector is None:
            vision.status = "skipped"
            vision.notes = ["vision disabled (VISION_PROVIDER=none)"]
            vision.duration_seconds = round(time.monotonic() - started, 2)
            return
        vision.provider = detector.name
        vision.model = detector.model
        class_names = [n.strip() for n in cfg.vision_class_names.split(",") if n.strip()]
        frames = analyze_video(
            media_path,
            detector,
            interval_seconds=cfg.vision_frame_interval_seconds,
            max_frames=cfg.vision_max_frames_per_analysis,
            class_names=class_names,
        )
        for index, frame in enumerate(frames):
            session.add(
                VisionObservation(
                    analysis_id=analysis.id,
                    frame_index=index,
                    frame_time=frame.t,
                    payload=frame.model_dump(),
                    suitable_for_tab=False,
                    model_name=detector.name,
                    model_version=detector.model,
                    ir_schema_version=IR_SCHEMA_VERSION,
                )
            )
        vision.notes = [
            f"{len(frames)} frames",
            "geometry and finger maps stay uncertain",
            "vision observations are not used to generate tab",
        ]
        if any(not frame.capo.available for frame in frames):
            vision.notes.append("capo class is unavailable; capo was not inferred from vision")
        vision.status = "succeeded"
        vision.duration_seconds = round(time.monotonic() - started, 2)
        warnings.append(
            "vision observations are stored for review only and are not used to generate tab"
        )
    except Exception as exc:
        message = _record_pipeline_error(vision, exc)
        vision.duration_seconds = round(time.monotonic() - started, 2)
        warnings.append(f"vision pipeline {vision.status}: {message}")
        if not isinstance(exc, (ProviderError, MediaError)):
            logger.exception("vision analysis %s crashed", analysis.id)


def _status(analysis: Analysis, name: str) -> str:
    try:
        return _pipeline(analysis, name).status
    except RuntimeError:
        return "skipped"


def _run_reconcile(
    session: Session,
    analysis: Analysis,
    duration: float,
    warnings: list[str],
) -> None:
    try:
        run = _pipeline(analysis, "reconcile")
    except RuntimeError:
        run = PipelineRun(
            analysis_id=analysis.id,
            name="reconcile",
            status="pending",
            notes=[],
            attempt=1,
        )
        session.add(run)
        analysis.pipeline_runs.append(run)
    run.status = "running"
    session.flush()
    started = time.monotonic()
    try:
        observations = list(
            session.execute(
                select(MusicalObservation)
                .where(MusicalObservation.analysis_id == analysis.id)
                .order_by(MusicalObservation.t_start, MusicalObservation.observation_key)
            ).scalars()
        )
        instructions: list[Instruction] = []
        for observation in observations:
            parsed_instruction = instruction_from_payload(
                dict(observation.payload or {}),
                {
                    "id": observation.observation_key,
                    "type": observation.type,
                    "source": observation.source,
                    "method": observation.method,
                    "segment_id": observation.segment_index,
                    "t_start": observation.t_start,
                    "t_end": observation.t_end,
                    "evidence": observation.evidence,
                },
            )
            if parsed_instruction is not None:
                instructions.append(parsed_instruction)
        notes = [
            NoteEvent(
                start=note.start_seconds,
                end=note.end_seconds,
                pitch_midi=note.pitch_midi,
                amplitude=note.amplitude,
            )
            for note in session.execute(
                select(AudioNoteEvent)
                .where(AudioNoteEvent.analysis_id == analysis.id)
                .order_by(AudioNoteEvent.start_seconds, AudioNoteEvent.pitch_midi)
            ).scalars()
        ]
        chords = [
            ChordEstimate(
                start=chord.start_seconds,
                end=chord.end_seconds,
                label=chord.label,
                score=chord.score,
            )
            for chord in session.execute(
                select(ChordEvent)
                .where(ChordEvent.analysis_id == analysis.id)
                .order_by(ChordEvent.start_seconds)
            ).scalars()
        ]
        frames: list[VisionFrame] = []
        for vision_row in session.execute(
            select(VisionObservation)
            .where(VisionObservation.analysis_id == analysis.id)
            .order_by(VisionObservation.frame_index)
        ).scalars():
            frame = vision_frame_from_payload(dict(vision_row.payload or {}))
            if frame is not None:
                frames.append(frame)
        corrections = []
        for correction_row in session.execute(
            select(UserCorrection).where(UserCorrection.analysis_id == analysis.id)
        ).scalars():
            parsed_correction = correction_from_row(
                str(correction_row.id),
                correction_row.kind,
                correction_row.t_start,
                correction_row.t_end,
                dict(correction_row.payload or {}),
            )
            if parsed_correction is not None:
                corrections.append(parsed_correction)
        segments = list(
            session.execute(
                select(TranscriptSegment)
                .where(TranscriptSegment.analysis_id == analysis.id)
                .order_by(TranscriptSegment.segment_index)
            ).scalars()
        )
        result = reconcile(
            instructions=instructions,
            notes=notes,
            chords=chords,
            frames=frames,
            corrections=corrections,
            beat_times=[float(value) for value in (analysis.beat_times or [])],
            tempo_bpm=analysis.tempo_bpm,
            duration=duration,
            speech_spans=[(item.start_seconds, item.end_seconds) for item in segments],
            speech_ok=_status(analysis, "speech") == "succeeded",
            audio_ok=_status(analysis, "audio") == "succeeded",
            vision_status=_status(analysis, "vision"),
        )
        existing = session.execute(
            select(ReconciliationRecord).where(ReconciliationRecord.analysis_id == analysis.id)
        ).scalar_one_or_none()
        payload = result.model_dump(mode="json")
        if existing is None:
            session.add(
                ReconciliationRecord(
                    analysis_id=analysis.id,
                    schema_version=result.schema_version,
                    ir_schema_version=result.ir_schema_version,
                    confidence=result.confidence,
                    needs_review=result.needs_review,
                    validation_ok=result.validation.ok,
                    payload=payload,
                )
            )
        else:
            existing.schema_version = result.schema_version
            existing.ir_schema_version = result.ir_schema_version
            existing.confidence = result.confidence
            existing.needs_review = result.needs_review
            existing.validation_ok = result.validation.ok
            existing.payload = payload
        run.notes = [
            f"{len(result.conflicts)} conflicts kept",
            f"{len(result.missing_evidence)} missing-evidence notes",
            (
                "vision used for ranking"
                if result.vision_used_for_ranking
                else "vision not used for ranking"
            ),
        ]
        if result.needs_review:
            warnings.append("reconciliation marked this analysis for review")
        if result.conflicts:
            warnings.append("contradictory evidence was kept and listed in reconciliation")
        run.status = "succeeded"
        run.duration_seconds = round(time.monotonic() - started, 2)
    except Exception as exc:
        message = _record_pipeline_error(run, exc)
        run.duration_seconds = round(time.monotonic() - started, 2)
        warnings.append(f"reconcile pipeline {run.status}: {message}")
        logger.exception("reconciliation %s crashed", analysis.id)


def run_speech_analysis(
    analysis_id: UUID,
    *,
    settings: Settings | None = None,
    transcriber_factory: Callable[[Settings], SpeechTranscriber] | None = None,
    llm_factory: Callable[[Settings], JsonLLM | None] | None = None,
    notes_factory: Callable[[Settings], NoteTranscriber] | None = None,
    detector_factory: Callable[[Settings], ObjectDetector | None] | None = None,
) -> None:
    cfg = settings or get_settings()
    make_transcriber = transcriber_factory or registry.get_transcriber
    make_llm = llm_factory or registry.get_llm
    make_notes = notes_factory or registry.get_note_transcriber
    make_detector = detector_factory or registry.get_detector

    with sync_session() as session:
        locked = session.execute(
            select(Analysis).where(Analysis.id == analysis_id).with_for_update()
        ).scalar_one_or_none()
        if locked is None:
            logger.warning("analysis %s was not found", analysis_id)
            return
        analysis = session.execute(
            select(Analysis)
            .options(
                selectinload(Analysis.pipeline_runs),
                selectinload(Analysis.jobs),
                selectinload(Analysis.media_asset),
            )
            .where(Analysis.id == analysis_id)
        ).scalar_one()
        if analysis.status in TERMINAL_STATUSES:
            return
        if analysis.status == "queued":
            transition(analysis, "preprocessing")
        elif analysis.status != "preprocessing":
            logger.warning("analysis %s is %s; skipping", analysis.id, analysis.status)
            return
        analysis.started_at = analysis.started_at or utcnow()
        job = _job(analysis)
        if job is not None:
            job.status = "running"
        preprocess = _pipeline(analysis, "preprocess")
        preprocess.status = "running"
        session.flush()

        asset = analysis.media_asset
        if asset is None:
            asset = session.get(MediaAsset, analysis.media_asset_id)
        if asset is None or asset.status != "ready" or not asset.rights_attested:
            _fail(session, analysis, "upload is not ready for analysis", "preprocess")
            return

        started = time.monotonic()
        suffix = Path(asset.original_filename).suffix.lower() or ".bin"
        try:
            with tempfile.TemporaryDirectory(prefix="nofret-analysis-") as tmp:
                media_path = Path(tmp) / f"source{suffix}"
                speech_wav = Path(tmp) / "speech.wav"
                audio_wav = Path(tmp) / "audio.wav"
                storage.download_object(asset.storage_key, str(media_path), cfg)
                info = probe(media_path)
                if not info.has_audio:
                    raise MediaError("media has no audio stream")
                if info.duration > cfg.max_media_duration_seconds:
                    raise MediaError(
                        f"media is {info.duration:.0f}s; the limit is "
                        f"{cfg.max_media_duration_seconds}s"
                    )
                extract_audio(media_path, speech_wav, SPEECH_SAMPLE_RATE)
                extract_audio(media_path, audio_wav, cfg.audio_sample_rate)
                derived_key = f"derived/{analysis.owner_id}/{analysis.id}/audio.wav"
                storage.upload_file(derived_key, str(audio_wav), "audio/wav", cfg)
                analysis.derived_audio_key = derived_key
                preprocess.status = "succeeded"
                preprocess.duration_seconds = round(time.monotonic() - started, 2)
                preprocess.notes = [
                    "extracted 16 khz mono wav for speech",
                    f"extracted {cfg.audio_sample_rate} hz mono wav for audio",
                ]
                transition(analysis, "analyzing")

                warnings: list[str] = []
                rejected: list[str] = []
                speech_ok = _run_speech(
                    session,
                    analysis,
                    speech_wav,
                    cfg,
                    make_transcriber,
                    make_llm,
                    warnings,
                    rejected,
                )
                audio_ok = _run_audio(session, analysis, audio_wav, cfg, make_notes, warnings)
                _run_vision(
                    session,
                    analysis,
                    media_path,
                    info.has_video,
                    cfg,
                    make_detector,
                    warnings,
                )
                if speech_ok or audio_ok:
                    _run_reconcile(session, analysis, info.duration, warnings)
                analysis.warnings = warnings
                analysis.rejected_extractions = rejected
                analysis.finished_at = utcnow()
                if not speech_ok and not audio_ok:
                    _fail(session, analysis, "neither speech nor audio analysis produced results")
                    return
                analysis.error = None
                # audio notes stay uncalibrated, and speech can leak into basic pitch
                transition(analysis, "completed_with_warnings")
                if job is not None:
                    job.status = "succeeded"
        except (MediaError, ProviderError) as exc:
            _fail(session, analysis, str(exc), "preprocess")
        except Exception as exc:
            logger.exception("analysis %s crashed", analysis_id)
            _fail(session, analysis, f"internal error: {type(exc).__name__}", "preprocess")
