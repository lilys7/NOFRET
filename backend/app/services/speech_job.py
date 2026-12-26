"""run speech transcription and instruction extraction for one analysis."""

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
from app.ai.interfaces import JsonLLM, SpeechTranscriber
from app.core.config import Settings, get_settings
from app.db.base import utcnow
from app.db.sync_session import sync_session
from app.integrations import storage
from app.media.ffmpeg import MediaError, extract_audio, probe
from app.models import (
    Analysis,
    AnalysisJob,
    MediaAsset,
    MusicalObservation,
    PipelineRun,
    TranscriptSegment,
)
from app.pipelines.ir import IR_SCHEMA_VERSION
from app.pipelines.speech.extractor import extract_with_llm
from app.pipelines.speech.rules import extract_rule_based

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


def run_speech_analysis(
    analysis_id: UUID,
    *,
    settings: Settings | None = None,
    transcriber_factory: Callable[[Settings], SpeechTranscriber] | None = None,
    llm_factory: Callable[[Settings], JsonLLM | None] | None = None,
) -> None:
    cfg = settings or get_settings()
    make_transcriber = transcriber_factory or registry.get_transcriber
    make_llm = llm_factory or registry.get_llm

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
            with tempfile.TemporaryDirectory(prefix="nofret-speech-") as tmp:
                media_path = Path(tmp) / f"source{suffix}"
                wav_path = Path(tmp) / "audio.wav"
                storage.download_object(asset.storage_key, str(media_path), cfg)
                info = probe(media_path)
                if not info.has_audio:
                    raise MediaError("media has no audio stream")
                if info.duration > cfg.max_media_duration_seconds:
                    raise MediaError(
                        f"media is {info.duration:.0f}s; the limit is "
                        f"{cfg.max_media_duration_seconds}s"
                    )
                extract_audio(media_path, wav_path, SPEECH_SAMPLE_RATE)
                derived_key = f"derived/{analysis.owner_id}/{analysis.id}/audio.wav"
                storage.upload_file(derived_key, str(wav_path), "audio/wav", cfg)
                analysis.derived_audio_key = derived_key
                preprocess.status = "succeeded"
                preprocess.duration_seconds = round(time.monotonic() - started, 2)
                preprocess.notes = ["extracted 16 khz mono wav"]
                transition(analysis, "analyzing")
                speech = _pipeline(analysis, "speech")
                speech.status = "running"
                session.flush()

                speech_started = time.monotonic()
                warnings: list[str] = []
                rejected: list[str] = []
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
                speech.duration_seconds = round(time.monotonic() - speech_started, 2)
                analysis.warnings = warnings
                analysis.rejected_extractions = rejected
                analysis.error = None
                analysis.finished_at = utcnow()
                final_status = "completed_with_warnings" if warnings else "completed"
                transition(analysis, final_status)
                if job is not None:
                    job.status = "succeeded"
        except ProviderUnavailableError as exc:
            speech = _pipeline(analysis, "speech")
            speech.status = "unavailable"
            speech.error = exc.message[:1000]
            preprocess = _pipeline(analysis, "preprocess")
            if preprocess.status == "running":
                preprocess.status = "failed"
                preprocess.error = exc.message[:1000]
            _fail(session, analysis, exc.message, None)
        except (MediaError, ProviderError) as exc:
            message = str(exc)
            pipeline = (
                "preprocess"
                if _pipeline(analysis, "preprocess").status != "succeeded"
                else "speech"
            )
            _fail(session, analysis, message, pipeline)
        except Exception as exc:
            logger.exception("speech analysis %s crashed", analysis_id)
            pipeline = (
                "preprocess"
                if _pipeline(analysis, "preprocess").status != "succeeded"
                else "speech"
            )
            _fail(session, analysis, f"internal error: {type(exc).__name__}", pipeline)
