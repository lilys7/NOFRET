"""analysis records, transcripts, instructions, audio events, and vision frames."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Analysis(TimestampMixin, Base):
    __tablename__ = "analyses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    media_asset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("media_assets.id", ondelete="CASCADE"), index=True
    )
    tutorial_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tutorials.id", ondelete="SET NULL"), index=True, nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), index=True, default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    ir_schema_version: Mapped[str] = mapped_column(String(32), default="0.1.0")
    speech_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    speech_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    llm_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    derived_audio_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list)
    rejected_extractions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    tempo_bpm: Mapped[float | None] = mapped_column(Float, nullable=True)
    beat_times: Mapped[list[float]] = mapped_column(JSONB, default=list)
    onset_times: Mapped[list[float]] = mapped_column(JSONB, default=list)
    repeated_patterns: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    audio_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    audio_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    owner = relationship("User", back_populates="analyses")
    media_asset = relationship("MediaAsset", back_populates="analyses")
    pipeline_runs = relationship(
        "PipelineRun", back_populates="analysis", cascade="all, delete-orphan"
    )
    jobs = relationship("AnalysisJob", back_populates="analysis", cascade="all, delete-orphan")
    transcript_segments = relationship(
        "TranscriptSegment", back_populates="analysis", cascade="all, delete-orphan"
    )
    observations = relationship(
        "MusicalObservation", back_populates="analysis", cascade="all, delete-orphan"
    )
    note_events = relationship(
        "AudioNoteEvent", back_populates="analysis", cascade="all, delete-orphan"
    )
    chord_events = relationship(
        "ChordEvent", back_populates="analysis", cascade="all, delete-orphan"
    )
    vision_observations = relationship(
        "VisionObservation", back_populates="analysis", cascade="all, delete-orphan"
    )
    user_corrections = relationship(
        "UserCorrection", back_populates="analysis", cascade="all, delete-orphan"
    )
    reconciliation = relationship(
        "ReconciliationRecord",
        back_populates="analysis",
        cascade="all, delete-orphan",
        uselist=False,
    )


class PipelineRun(TimestampMixin, Base):
    __tablename__ = "pipeline_runs"
    __table_args__ = (
        UniqueConstraint("analysis_id", "name", "attempt", name="uq_pipeline_runs_analysis_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="pending")
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[list[str]] = mapped_column(JSONB, default=list)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, default=1)

    analysis = relationship("Analysis", back_populates="pipeline_runs")


class AnalysisJob(TimestampMixin, Base):
    __tablename__ = "analysis_jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    celery_task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    status: Mapped[str] = mapped_column(String(32), default="queued")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    analysis = relationship("Analysis", back_populates="jobs")


class TranscriptSegment(TimestampMixin, Base):
    __tablename__ = "transcript_segments"
    __table_args__ = (
        UniqueConstraint("analysis_id", "segment_index", name="uq_transcript_segments_index"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    segment_index: Mapped[int] = mapped_column(Integer)
    start_seconds: Mapped[float] = mapped_column(Float)
    end_seconds: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
    avg_logprob: Mapped[float | None] = mapped_column(Float, nullable=True)
    no_speech_prob: Mapped[float | None] = mapped_column(Float, nullable=True)
    words: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    model_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ir_schema_version: Mapped[str] = mapped_column(String(32), default="0.1.0")

    analysis = relationship("Analysis", back_populates="transcript_segments")


class MusicalObservation(TimestampMixin, Base):
    __tablename__ = "musical_observations"
    __table_args__ = (
        UniqueConstraint("analysis_id", "observation_key", name="uq_musical_observations_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    observation_key: Mapped[str] = mapped_column(String(64))
    type: Mapped[str] = mapped_column(String(32), index=True)
    source: Mapped[str] = mapped_column(String(32))
    method: Mapped[str] = mapped_column(String(16))
    extractor_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    segment_index: Mapped[int] = mapped_column(Integer)
    t_start: Mapped[float] = mapped_column(Float)
    t_end: Mapped[float] = mapped_column(Float)
    evidence: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    model_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ir_schema_version: Mapped[str] = mapped_column(String(32), default="0.1.0")

    analysis = relationship("Analysis", back_populates="observations")


class AudioNoteEvent(TimestampMixin, Base):
    __tablename__ = "audio_note_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    start_seconds: Mapped[float] = mapped_column(Float)
    end_seconds: Mapped[float] = mapped_column(Float)
    pitch_midi: Mapped[int] = mapped_column(Integer)
    amplitude: Mapped[float] = mapped_column(Float)
    model_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ir_schema_version: Mapped[str] = mapped_column(String(32), default="0.1.0")

    analysis = relationship("Analysis", back_populates="note_events")


class ChordEvent(TimestampMixin, Base):
    __tablename__ = "chord_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    start_seconds: Mapped[float] = mapped_column(Float)
    end_seconds: Mapped[float] = mapped_column(Float)
    label: Mapped[str] = mapped_column(String(16))
    score: Mapped[float] = mapped_column(Float)
    model_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ir_schema_version: Mapped[str] = mapped_column(String(32), default="0.1.0")

    analysis = relationship("Analysis", back_populates="chord_events")


class VisionObservation(TimestampMixin, Base):
    __tablename__ = "vision_observations"
    __table_args__ = (
        UniqueConstraint("analysis_id", "frame_index", name="uq_vision_observations_frame"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    frame_index: Mapped[int] = mapped_column(Integer)
    frame_time: Mapped[float] = mapped_column(Float)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    suitable_for_tab: Mapped[bool] = mapped_column(Boolean, default=False)
    model_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ir_schema_version: Mapped[str] = mapped_column(String(32), default="0.3.0")

    analysis = relationship("Analysis", back_populates="vision_observations")


class UserCorrection(TimestampMixin, Base):
    __tablename__ = "user_corrections"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(32))
    t_start: Mapped[float] = mapped_column(Float)
    t_end: Mapped[float] = mapped_column(Float)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    analysis = relationship("Analysis", back_populates="user_corrections")


class ReconciliationRecord(TimestampMixin, Base):
    __tablename__ = "reconciliation_results"
    __table_args__ = (UniqueConstraint("analysis_id", name="uq_reconciliation_results_analysis"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    schema_version: Mapped[str] = mapped_column(String(32))
    ir_schema_version: Mapped[str] = mapped_column(String(32))
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=True)
    validation_ok: Mapped[bool] = mapped_column(Boolean, default=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    analysis = relationship("Analysis", back_populates="reconciliation")
