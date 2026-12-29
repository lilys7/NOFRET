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
    audio_provider: str | None = None
    audio_model: str | None = None
    tempo_bpm: float | None = None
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


class NoteEventResponse(BaseModel):
    start_seconds: float
    end_seconds: float
    pitch_midi: int
    pitch_name: str
    amplitude: float


class ChordEventResponse(BaseModel):
    start_seconds: float
    end_seconds: float
    label: str
    score: float


class RepeatedPatternResponse(BaseModel):
    pitches: list[int]
    pitch_names: list[str]
    starts: list[float]
    occurrences: int


class SetupWindowResponse(BaseModel):
    start_seconds: float
    end_seconds: float
    tuning_name: str
    tuning_open_midi: list[int]
    capo: int
    tuning_status: str
    capo_status: str
    instruction_ids: list[str]
    evidence: list[str]


class SetupTimelineResponse(BaseModel):
    analysis_id: UUID
    duration_seconds: float
    tuning_name: str
    tuning_status: str
    capo: int
    capo_status: str
    changes: bool
    windows: list[SetupWindowResponse]
    conflicts: list[str]


class AudioAnalysisResponse(BaseModel):
    analysis_id: UUID
    audio_provider: str | None
    audio_model: str | None
    tempo_bpm: float | None
    beat_times: list[float]
    onset_times: list[float]
    notes: list[NoteEventResponse]
    chords: list[ChordEventResponse]
    patterns: list[RepeatedPatternResponse]


class VisionFrameResponse(BaseModel):
    frame_index: int
    frame_time: float
    suitable_for_tab: bool
    payload: dict[str, Any]


class VisionAnalysisResponse(BaseModel):
    analysis_id: UUID
    vision_provider: str | None
    vision_model: str | None
    suitable_for_tab: bool
    frames: list[VisionFrameResponse]


class ReconciliationResponse(BaseModel):
    analysis_id: UUID
    schema_version: str
    ir_schema_version: str
    confidence: float
    confidence_calibrated: bool
    needs_review: bool
    review_reasons: list[str]
    validation_ok: bool
    vision_used_for_ranking: bool
    conflicts: list[dict[str, Any]]
    missing_evidence: list[dict[str, Any]]
    notes: list[dict[str, Any]]
    evidence_count: int
    user_correction_ids: list[str]
    arrangement_stored: bool
    warnings: list[str]
