"""speech and audio analysis endpoints for authorized uploads."""

from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, DbSession, require_csrf
from app.schemas.analysis import (
    AnalysisCreateRequest,
    AnalysisListResponse,
    AnalysisResponse,
    AudioAnalysisResponse,
    InstructionListResponse,
    ReconciliationResponse,
    SetupTimelineResponse,
    TranscriptResponse,
    VisionAnalysisResponse,
)
from app.services import analyses as analysis_service

router = APIRouter(tags=["analyses"])


@router.post("/analyses", response_model=AnalysisResponse, dependencies=[Depends(require_csrf)])
async def create_analysis(
    payload: AnalysisCreateRequest, db: DbSession, user: CurrentUser
) -> AnalysisResponse:
    return await analysis_service.create_analysis(db, user, payload)


@router.get("/analyses/{analysis_id}", response_model=AnalysisResponse)
async def get_analysis(analysis_id: UUID, db: DbSession, user: CurrentUser) -> AnalysisResponse:
    return await analysis_service.get_analysis(db, user, analysis_id)


@router.get("/analyses/{analysis_id}/transcript", response_model=TranscriptResponse)
async def get_transcript(analysis_id: UUID, db: DbSession, user: CurrentUser) -> TranscriptResponse:
    return await analysis_service.get_transcript(db, user, analysis_id)


@router.get("/analyses/{analysis_id}/instructions", response_model=InstructionListResponse)
async def get_instructions(
    analysis_id: UUID, db: DbSession, user: CurrentUser
) -> InstructionListResponse:
    return await analysis_service.get_instructions(db, user, analysis_id)


@router.get("/analyses/{analysis_id}/audio", response_model=AudioAnalysisResponse)
async def get_audio(analysis_id: UUID, db: DbSession, user: CurrentUser) -> AudioAnalysisResponse:
    return await analysis_service.get_audio(db, user, analysis_id)


@router.get("/analyses/{analysis_id}/setup", response_model=SetupTimelineResponse)
async def get_setup(analysis_id: UUID, db: DbSession, user: CurrentUser) -> SetupTimelineResponse:
    return await analysis_service.get_setup(db, user, analysis_id)


@router.get("/analyses/{analysis_id}/vision", response_model=VisionAnalysisResponse)
async def get_vision(analysis_id: UUID, db: DbSession, user: CurrentUser) -> VisionAnalysisResponse:
    return await analysis_service.get_vision(db, user, analysis_id)


@router.get("/analyses/{analysis_id}/reconciliation", response_model=ReconciliationResponse)
async def get_reconciliation(
    analysis_id: UUID, db: DbSession, user: CurrentUser
) -> ReconciliationResponse:
    return await analysis_service.get_reconciliation(db, user, analysis_id)


@router.get("/users/me/analyses", response_model=AnalysisListResponse)
async def list_analyses(db: DbSession, user: CurrentUser) -> AnalysisListResponse:
    items = await analysis_service.list_analyses(db, user)
    return AnalysisListResponse(items=[analysis_service.analysis_response(item) for item in items])
