"""analysis request and response schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl


class AnalysisCreateRequest(BaseModel):
    media_asset_id: UUID
    source_url: HttpUrl | None = None


class PipelineRunResponse(BaseModel):
    name: str
    status: str
    provider: str | None = None
    model: str | None = None
    error: str | None = None
    notes: list[str] = Field(default_factory=list)
    duration_seconds: float | None = None


class AnalysisResponse(BaseModel):
    id: UUID
    media_asset_id: UUID
    tutorial_id: UUID | None
    status: str
    error: str | None
    ir_schema_version: str
    speech_provider: str | None
    speech_model: str | None
    llm_provider: str | None
    llm_model: str | None
    warnings: list[str]
    rejected_extractions: list[str]
    pipelines: list[PipelineRunResponse]
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class AnalysisListResponse(BaseModel):
    items: list[AnalysisResponse]


class TranscriptWordResponse(BaseModel):
    start: float
    end: float
    text: str
    probability: float | None = None


class TranscriptSegmentResponse(BaseModel):
    segment_index: int
    start_seconds: float
    end_seconds: float
    text: str
    words: list[TranscriptWordResponse] = Field(default_factory=list)


class TranscriptResponse(BaseModel):
    analysis_id: UUID
    speech_provider: str | None
    speech_model: str | None
    segments: list[TranscriptSegmentResponse]


class InstructionResponse(BaseModel):
    observation_key: str
    type: str
    source: str
    method: str
    extractor_model: str | None
    segment_index: int
    t_start: float
    t_end: float
    evidence: str
    payload: dict[str, Any]


class InstructionListResponse(BaseModel):
    analysis_id: UUID
    items: list[InstructionResponse]
    rejected_extractions: list[str]
