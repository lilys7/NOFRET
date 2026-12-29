"""create and read speech, audio, and vision analyses for owned uploads."""

from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.interfaces import NoteEvent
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
    ReconciliationRecord,
    TranscriptSegment,
    User,
    UserCorrection,
    VisionObservation,
)
from app.music.pitch import midi_to_name
from app.pipelines.ir import IR_SCHEMA_VERSION, ChordEstimate, Instruction, ReconciliationResult
from app.pipelines.reconciliation.engine import reconcile
from app.pipelines.reconciliation.load import (
    correction_from_row,
    instruction_from_payload,
    vision_frame_from_payload,
)
from app.pipelines.setup import build_setup_timeline, summarize_setup
from app.schemas.analysis import (
    AnalysisCreateRequest,
    AnalysisResponse,
    AudioAnalysisResponse,
    ChordEventResponse,
    InstructionListResponse,
    InstructionResponse,
    NoteEventResponse,
    PipelineRunResponse,
    ReconciliationResponse,
    RepeatedPatternResponse,
    SetupTimelineResponse,
    SetupWindowResponse,
    TranscriptResponse,
    TranscriptSegmentResponse,
    TranscriptWordResponse,
    VisionAnalysisResponse,
    VisionFrameResponse,
)

ACTIVE_STATUSES = {"pending", "queued", "preprocessing", "analyzing"}
REUSABLE_STATUSES = ACTIVE_STATUSES | {"completed", "completed_with_warnings"}
PIPELINE_NAMES = ("preprocess", "speech", "audio", "vision", "reconcile")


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


async def _load_analysis(
    db: AsyncSession, owner: User, analysis_id: UUID, *, media: bool = False
) -> Analysis:
    options = [selectinload(Analysis.pipeline_runs)]
    if media:
        options.append(selectinload(Analysis.media_asset))
    result = await db.execute(select(Analysis).options(*options).where(Analysis.id == analysis_id))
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
                status="pending",
                notes=[],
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


def _instruction_from_observation(item: MusicalObservation) -> Instruction | None:
    payload = dict(item.payload or {})
    payload.setdefault("id", item.observation_key)
    payload.setdefault("type", item.type)
    payload.setdefault("source", item.source)
    payload.setdefault("method", item.method)
    payload.setdefault("segment_id", item.segment_index)
    payload.setdefault("t_start", item.t_start)
    payload.setdefault("t_end", item.t_end)
    payload.setdefault("evidence", item.evidence)
    try:
        return Instruction.model_validate(payload)
    except ValueError:
        return None


async def get_setup(db: AsyncSession, owner: User, analysis_id: UUID) -> SetupTimelineResponse:
    analysis = await _load_analysis(db, owner, analysis_id, media=True)
    result = await db.execute(
        select(MusicalObservation)
        .where(MusicalObservation.analysis_id == analysis.id)
        .order_by(MusicalObservation.t_start, MusicalObservation.observation_key)
    )
    instructions = [
        inst
        for item in result.scalars()
        if (inst := _instruction_from_observation(item)) is not None
    ]
    duration = float(analysis.media_asset.duration_seconds or 0.0)
    if duration <= 0:
        duration = max((inst.t_end for inst in instructions), default=0.0)
    windows, conflicts = build_setup_timeline(instructions, duration)
    tuning, _tuning_obj, capo = summarize_setup(windows, instructions)
    return SetupTimelineResponse(
        analysis_id=analysis.id,
        duration_seconds=duration,
        tuning_name=tuning.name,
        tuning_status=tuning.status,
        capo=capo.fret,
        capo_status=capo.status,
        changes=len({(window.tuning_name, window.capo) for window in windows}) > 1,
        windows=[
            SetupWindowResponse(
                start_seconds=window.start,
                end_seconds=window.end,
                tuning_name=window.tuning_name,
                tuning_open_midi=window.tuning_open_midi,
                capo=window.capo,
                tuning_status=window.tuning_status,
                capo_status=window.capo_status,
                instruction_ids=window.instruction_ids,
                evidence=window.evidence,
            )
            for window in windows
        ],
        conflicts=[conflict.description for conflict in conflicts],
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


async def get_vision(db: AsyncSession, owner: User, analysis_id: UUID) -> VisionAnalysisResponse:
    analysis = await _load_analysis(db, owner, analysis_id)
    result = await db.execute(
        select(VisionObservation)
        .where(VisionObservation.analysis_id == analysis.id)
        .order_by(VisionObservation.frame_index)
    )
    frames = list(result.scalars())
    vision_run = next((run for run in analysis.pipeline_runs if run.name == "vision"), None)
    return VisionAnalysisResponse(
        analysis_id=analysis.id,
        vision_provider=vision_run.provider if vision_run else None,
        vision_model=vision_run.model if vision_run else None,
        suitable_for_tab=False,
        frames=[
            VisionFrameResponse(
                frame_index=item.frame_index,
                frame_time=item.frame_time,
                suitable_for_tab=False,
                payload=dict(item.payload or {}),
            )
            for item in frames
        ],
    )


def _reconciliation_response(
    analysis_id: UUID, result: ReconciliationResult
) -> ReconciliationResponse:
    return ReconciliationResponse(
        analysis_id=analysis_id,
        schema_version=result.schema_version,
        ir_schema_version=result.ir_schema_version,
        confidence=result.confidence,
        confidence_calibrated=result.confidence_calibrated,
        needs_review=result.needs_review,
        review_reasons=result.review_reasons,
        validation_ok=result.validation.ok,
        vision_used_for_ranking=result.vision_used_for_ranking,
        conflicts=[item.model_dump(mode="json") for item in result.conflicts],
        missing_evidence=[item.model_dump(mode="json") for item in result.missing_evidence],
        notes=[item.model_dump(mode="json") for item in result.notes],
        evidence_count=len(result.evidence),
        user_correction_ids=result.user_correction_ids,
        arrangement_stored=result.arrangement is not None,
        warnings=result.warnings,
    )


async def _rebuild_reconciliation(
    db: AsyncSession, owner: User, analysis: Analysis
) -> ReconciliationResult:
    loaded = await _load_analysis(db, owner, analysis.id, media=True)
    observations = await db.execute(
        select(MusicalObservation)
        .where(MusicalObservation.analysis_id == loaded.id)
        .order_by(MusicalObservation.t_start, MusicalObservation.observation_key)
    )
    instructions: list[Instruction] = []
    for observation in observations.scalars():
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
        for note in (
            await db.execute(
                select(AudioNoteEvent)
                .where(AudioNoteEvent.analysis_id == loaded.id)
                .order_by(AudioNoteEvent.start_seconds, AudioNoteEvent.pitch_midi)
            )
        ).scalars()
    ]
    chords = [
        ChordEstimate(
            start=chord.start_seconds,
            end=chord.end_seconds,
            label=chord.label,
            score=chord.score,
        )
        for chord in (
            await db.execute(
                select(ChordEvent)
                .where(ChordEvent.analysis_id == loaded.id)
                .order_by(ChordEvent.start_seconds)
            )
        ).scalars()
    ]
    frames = []
    for vision_row in (
        await db.execute(
            select(VisionObservation)
            .where(VisionObservation.analysis_id == loaded.id)
            .order_by(VisionObservation.frame_index)
        )
    ).scalars():
        frame = vision_frame_from_payload(dict(vision_row.payload or {}))
        if frame is not None:
            frames.append(frame)
    corrections = []
    for correction_row in (
        await db.execute(select(UserCorrection).where(UserCorrection.analysis_id == loaded.id))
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
        (
            await db.execute(
                select(TranscriptSegment)
                .where(TranscriptSegment.analysis_id == loaded.id)
                .order_by(TranscriptSegment.segment_index)
            )
        ).scalars()
    )
    statuses = {run.name: run.status for run in loaded.pipeline_runs}
    duration = float(loaded.media_asset.duration_seconds or 0.0) if loaded.media_asset else 0.0
    return reconcile(
        instructions=instructions,
        notes=notes,
        chords=chords,
        frames=frames,
        corrections=corrections,
        beat_times=[float(value) for value in (loaded.beat_times or [])],
        tempo_bpm=loaded.tempo_bpm,
        duration=duration,
        speech_spans=[(item.start_seconds, item.end_seconds) for item in segments],
        speech_ok=statuses.get("speech") == "succeeded",
        audio_ok=statuses.get("audio") == "succeeded",
        vision_status=statuses.get("vision", "skipped"),
    )


async def get_reconciliation(
    db: AsyncSession, owner: User, analysis_id: UUID
) -> ReconciliationResponse:
    analysis = await _load_analysis(db, owner, analysis_id)
    stored = await db.execute(
        select(ReconciliationRecord).where(ReconciliationRecord.analysis_id == analysis.id)
    )
    row = stored.scalar_one_or_none()
    if row is not None:
        result = ReconciliationResult.model_validate(row.payload)
        return _reconciliation_response(analysis.id, result)
    if analysis.status not in {"completed", "completed_with_warnings"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="reconciliation is not ready",
        )
    result = await _rebuild_reconciliation(db, owner, analysis)
    return _reconciliation_response(analysis.id, result)
