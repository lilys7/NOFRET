"""create and read speech and audio analyses for owned uploads."""

from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.rate_limit import enforce_analysis_rate_limit
from app.db.base import utcnow
from app.models import (
    Analysis,
    AnalysisJob,
    AudioNoteEvent,
    ChordEvent,
    MediaAsset,
    MusicalObservation,
    PipelineRun,
    User,
)
from app.music.pitch import midi_to_name
from app.pipelines.ir import IR_SCHEMA_VERSION
from app.schemas.analysis import (
    AnalysisCreateRequest,
    AnalysisResponse,
    AudioAnalysisResponse,
    ChordEventResponse,
    InstructionListResponse,
    InstructionResponse,
    NoteEventResponse,
    PipelineRunResponse,
    RepeatedPatternResponse,
    TranscriptResponse,
    TranscriptSegmentResponse,
    TranscriptWordResponse,
)

ACTIVE_STATUSES = {"pending", "queued", "preprocessing", "analyzing"}
REUSABLE_STATUSES = ACTIVE_STATUSES | {"completed", "completed_with_warnings"}
PIPELINE_NAMES = ("preprocess", "speech", "audio", "vision")


def analysis_response(analysis: Analysis) -> AnalysisResponse:
    pipelines = sorted(analysis.pipeline_runs, key=lambda run: run.name)
    return AnalysisResponse(
        id=analysis.id,
        media_asset_id=analysis.media_asset_id,
        tutorial_id=analysis.tutorial_id,
        status=analysis.status,
        error=analysis.error,
        ir_schema_version=analysis.ir_schema_version,
        speech_provider=analysis.speech_provider,
        speech_model=analysis.speech_model,
        llm_provider=analysis.llm_provider,
        llm_model=analysis.llm_model,
        audio_provider=analysis.audio_provider,
        audio_model=analysis.audio_model,
        tempo_bpm=analysis.tempo_bpm,
        warnings=list(analysis.warnings or []),
        rejected_extractions=list(analysis.rejected_extractions or []),
        pipelines=[
            PipelineRunResponse(
                name=run.name,
                status=run.status,
                provider=run.provider,
                model=run.model,
                error=run.error,
                notes=list(run.notes or []),
                duration_seconds=run.duration_seconds,
            )
            for run in pipelines
        ],
        created_at=analysis.created_at,
        started_at=analysis.started_at,
        finished_at=analysis.finished_at,
    )


def _reject_unsupported_source(payload: AnalysisCreateRequest) -> None:
    if payload.source_url is None:
        return
    host = str(payload.source_url.host or "").lower()
    if "youtube.com" in host or "youtu.be" in host:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="youtube videos cannot be analyzed; upload a recording you have rights to",
        )
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="unsupported media source; upload a local recording you have rights to",
    )


async def _load_analysis(db: AsyncSession, owner: User, analysis_id: UUID) -> Analysis:
    result = await db.execute(
        select(Analysis)
        .options(selectinload(Analysis.pipeline_runs))
        .where(Analysis.id == analysis_id)
    )
    analysis = result.scalar_one_or_none()
    if analysis is None or analysis.owner_id != owner.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="analysis not found")
    return analysis


async def create_analysis(
    db: AsyncSession, owner: User, payload: AnalysisCreateRequest
) -> AnalysisResponse:
    settings = get_settings()
    _reject_unsupported_source(payload)
    asset = await db.get(MediaAsset, payload.media_asset_id)
    if asset is None or asset.owner_id != owner.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="upload not found")
    if not asset.rights_attested:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="rights attestation is required before analysis",
        )
    if asset.status != "ready":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="upload must be validated before analysis",
        )

    existing = await db.execute(
        select(Analysis)
        .options(selectinload(Analysis.pipeline_runs))
        .where(
            Analysis.owner_id == owner.id,
            Analysis.media_asset_id == asset.id,
            Analysis.status.in_(REUSABLE_STATUSES),
        )
        .order_by(Analysis.created_at.desc())
    )
    current = existing.scalars().first()
    if current is not None:
        return analysis_response(current)

    await enforce_analysis_rate_limit(str(owner.id))
    start_of_day = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    counted = await db.execute(
        select(func.count())
        .select_from(Analysis)
        .where(Analysis.owner_id == owner.id, Analysis.created_at >= start_of_day)
    )
    if int(counted.scalar_one()) >= settings.user_max_analyses_per_day:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="daily analysis limit reached",
        )

    analysis = Analysis(
        id=uuid4(),
        owner_id=owner.id,
        media_asset_id=asset.id,
        tutorial_id=asset.tutorial_id,
        status="pending",
        ir_schema_version=IR_SCHEMA_VERSION,
        warnings=[],
        rejected_extractions=[],
        beat_times=[],
        onset_times=[],
        repeated_patterns=[],
    )
    db.add(analysis)
    await db.flush()
    for name in PIPELINE_NAMES:
        db.add(
            PipelineRun(
                analysis_id=analysis.id,
                name=name,
                status="skipped" if name == "vision" else "pending",
                notes=["vision analysis starts in a later phase"] if name == "vision" else [],
                attempt=1,
            )
        )
    job = AnalysisJob(
        analysis_id=analysis.id,
        idempotency_key=f"{owner.id}:{asset.id}:speech:{analysis.id}",
        status="queued",
        expires_at=utcnow() + timedelta(hours=settings.job_expiration_hours),
    )
    db.add(job)
    analysis.status = "queued"
    await db.commit()

    from app.workers.tasks import run_speech_analysis_task

    try:
        async_result = run_speech_analysis_task.apply_async(args=[str(analysis.id)], queue="cpu")
        job.celery_task_id = async_result.id
        await db.commit()
        await db.refresh(job)
    except Exception as exc:
        analysis.status = "failed"
        analysis.error = "could not queue the analysis job"
        job.status = "failed"
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="analysis worker is unavailable",
        ) from exc

    return await get_analysis(db, owner, analysis.id)


async def get_analysis(db: AsyncSession, owner: User, analysis_id: UUID) -> AnalysisResponse:
    analysis = await _load_analysis(db, owner, analysis_id)
    return analysis_response(analysis)


async def list_analyses(db: AsyncSession, owner: User) -> list[Analysis]:
    result = await db.execute(
        select(Analysis)
        .options(selectinload(Analysis.pipeline_runs))
        .where(Analysis.owner_id == owner.id)
        .order_by(Analysis.created_at.desc())
    )
    return list(result.scalars())


async def get_transcript(db: AsyncSession, owner: User, analysis_id: UUID) -> TranscriptResponse:
    analysis = await _load_analysis(db, owner, analysis_id)
    result = await db.execute(
        select(Analysis)
        .options(selectinload(Analysis.transcript_segments))
        .where(Analysis.id == analysis.id)
    )
    loaded = result.scalar_one()
    segments = sorted(loaded.transcript_segments, key=lambda item: item.segment_index)
    return TranscriptResponse(
        analysis_id=loaded.id,
        speech_provider=loaded.speech_provider,
        speech_model=loaded.speech_model,
        segments=[
            TranscriptSegmentResponse(
                segment_index=item.segment_index,
                start_seconds=item.start_seconds,
                end_seconds=item.end_seconds,
                text=item.text,
                words=[TranscriptWordResponse.model_validate(word) for word in (item.words or [])],
            )
            for item in segments
        ],
    )


async def get_instructions(
    db: AsyncSession, owner: User, analysis_id: UUID
) -> InstructionListResponse:
    analysis = await _load_analysis(db, owner, analysis_id)
    result = await db.execute(
        select(MusicalObservation)
        .where(MusicalObservation.analysis_id == analysis.id)
        .order_by(MusicalObservation.t_start, MusicalObservation.observation_key)
    )
    items = list(result.scalars())
    return InstructionListResponse(
        analysis_id=analysis.id,
        items=[
            InstructionResponse(
                observation_key=item.observation_key,
                type=item.type,
                source=item.source,
                method=item.method,
                extractor_model=item.extractor_model,
                segment_index=item.segment_index,
                t_start=item.t_start,
                t_end=item.t_end,
                evidence=item.evidence,
                payload=dict(item.payload or {}),
            )
            for item in items
        ],
        rejected_extractions=list(analysis.rejected_extractions or []),
    )


async def get_audio(db: AsyncSession, owner: User, analysis_id: UUID) -> AudioAnalysisResponse:
    analysis = await _load_analysis(db, owner, analysis_id)
    notes = await db.execute(
        select(AudioNoteEvent)
        .where(AudioNoteEvent.analysis_id == analysis.id)
        .order_by(AudioNoteEvent.start_seconds, AudioNoteEvent.pitch_midi)
    )
    chords = await db.execute(
        select(ChordEvent)
        .where(ChordEvent.analysis_id == analysis.id)
        .order_by(ChordEvent.start_seconds)
    )
    patterns = []
    for item in analysis.repeated_patterns or []:
        pitches = [int(pitch) for pitch in item.get("pitches", [])]
        patterns.append(
            RepeatedPatternResponse(
                pitches=pitches,
                pitch_names=[midi_to_name(pitch) for pitch in pitches],
                starts=[float(start) for start in item.get("starts", [])],
                occurrences=int(item.get("occurrences", len(item.get("starts", [])))),
            )
        )
    return AudioAnalysisResponse(
        analysis_id=analysis.id,
        audio_provider=analysis.audio_provider,
        audio_model=analysis.audio_model,
        tempo_bpm=analysis.tempo_bpm,
        beat_times=[float(value) for value in (analysis.beat_times or [])],
        onset_times=[float(value) for value in (analysis.onset_times or [])],
        notes=[
            NoteEventResponse(
                start_seconds=item.start_seconds,
                end_seconds=item.end_seconds,
                pitch_midi=item.pitch_midi,
                pitch_name=midi_to_name(item.pitch_midi),
                amplitude=item.amplitude,
            )
            for item in notes.scalars()
        ],
        chords=[
            ChordEventResponse(
                start_seconds=item.start_seconds,
                end_seconds=item.end_seconds,
                label=item.label,
                score=item.score,
            )
            for item in chords.scalars()
        ],
        patterns=patterns,
    )
