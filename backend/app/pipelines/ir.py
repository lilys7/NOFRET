"""versioned intermediate representation shared by all pipelines.

readers must accept every earlier minor version. breaking changes bump the major version.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.ai.interfaces import Detection, NoteEvent, Transcript
from app.media.ffmpeg import MediaInfo
from app.music.tab import TabArrangement

IR_SCHEMA_VERSION = "0.4.0"
RECONCILIATION_SCHEMA_VERSION = "0.1.0"

SourceType = Literal[
    "transcript_explicit",
    "transcript_inferred",
    "audio_detected",
    "vision_detected",
    "music_theory_inferred",
    "user_corrected",
    "assumed_default",
]
PipelineStatus = Literal["pending", "running", "succeeded", "failed", "skipped", "unavailable"]
InstructionType = Literal[
    "tuning",
    "capo",
    "chord",
    "chord_progression",
    "finger_placement",
    "picking_pattern",
    "strumming_pattern",
    "technique",
    "section",
    "tempo",
    "other",
]


class PipelineRun(BaseModel):
    name: Literal["speech", "audio", "vision"]
    status: PipelineStatus = "pending"
    provider: str | None = None
    model: str | None = None
    error: str | None = None
    duration_seconds: float | None = None
    notes: list[str] = Field(default_factory=list)


class Instruction(BaseModel):
    """one musical statement extracted from the transcript, with its evidence."""

    id: str
    type: InstructionType
    source: SourceType
    method: Literal["rule", "llm", "user"]
    extractor_model: str | None = None
    segment_id: int
    t_start: float
    t_end: float
    evidence: str
    chord: str | None = None
    chord_valid: bool | None = None
    chords: list[str] = Field(default_factory=list)
    tuning_name: str | None = None
    tuning_open_midi: list[int] | None = None
    capo_fret: int | None = None
    string_ref: str | None = None
    string_numbers: list[int] = Field(default_factory=list)
    string_ambiguous: bool = False
    fret: int | None = None
    finger: str | None = None
    technique: str | None = None
    section: str | None = None
    pattern: str | None = None
    tempo_bpm: float | None = None


class ChordEstimate(BaseModel):
    start: float
    end: float
    label: str
    score: float
    source: SourceType = "audio_detected"


class FretLandmark(BaseModel):
    index: int
    center: tuple[float, float]
    bbox: tuple[float, float, float, float]
    confidence: float


class StringLane(BaseModel):
    lane: int
    start: tuple[float, float]
    end: tuple[float, float]
    # 1 = highest string, 6 = lowest; left unset while camera orientation is unknown
    string_number: int | None = None
    uncertain: bool = True


class FretboardGeometry(BaseModel):
    status: Literal[
        "ok",
        "estimated_from_frets",
        "missing_fretboard",
        "too_few_landmarks",
    ]
    fretboard_bbox: tuple[float, float, float, float] | None = None
    fretboard_confidence: float | None = None
    neck_axis: tuple[float, float] | None = None
    cross_axis: tuple[float, float] | None = None
    origin: tuple[float, float] | None = None
    neck_range: tuple[float, float] | None = None
    cross_range: tuple[float, float] | None = None
    frets: list[FretLandmark] = Field(default_factory=list)
    dots: list[dict[str, object]] = Field(default_factory=list)
    strings: list[StringLane] = Field(default_factory=list)
    geometry_confidence: float = 0.0
    notes: list[str] = Field(default_factory=list)


class FingerObservation(BaseModel):
    bbox: tuple[float, float, float, float]
    confidence: float
    status: Literal["mapped", "uncertain", "off_fretboard"]
    contact: Literal["unknown"] = "unknown"
    track_id: int | None = None
    lane: int | None = None
    string_number: int | None = None
    visible_fret_index: int | None = None
    absolute_fret: int | None = None
    notes: list[str] = Field(default_factory=list)


class CapoObservation(BaseModel):
    available: bool = False
    detected: bool = False
    fret: int | None = None
    confidence: float | None = None
    bbox: tuple[float, float, float, float] | None = None
    reason: str = (
        "detector classes are dot,finger,fret,fretboard; no capo class is available, "
        "so capo is not inferred from frets or dots"
    )


class TrackObservation(BaseModel):
    track_id: int
    class_name: str
    bbox: tuple[float, float, float, float]
    confidence: float


class VisionFrame(BaseModel):
    t: float
    detections: list[Detection]
    geometry: FretboardGeometry | None = None
    fingers: list[FingerObservation] = Field(default_factory=list)
    capo: CapoObservation = Field(default_factory=CapoObservation)
    tracks: list[TrackObservation] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    # vision stays independent evidence until it is evaluated for tab generation
    suitable_for_tab: bool = False


class Candidate(BaseModel):
    value: str
    source: SourceType
    instruction_ids: list[str] = Field(default_factory=list)
    support: int = 1
    first_seen: float | None = None


class ResolvedTuning(BaseModel):
    name: str
    open_midi: list[int]
    status: Literal["explicit", "assumed_default", "conflicting"]
    candidates: list[Candidate] = Field(default_factory=list)


class ResolvedCapo(BaseModel):
    fret: int
    status: Literal["explicit", "not_stated", "conflicting"]
    candidates: list[Candidate] = Field(default_factory=list)


SetupFieldStatus = Literal["stated", "carried", "assumed_default", "not_stated"]


class SetupWindow(BaseModel):
    """one stretch of the recording that uses a single tuning and capo."""

    start: float
    end: float
    tuning_name: str
    tuning_open_midi: list[int]
    capo: int
    tuning_status: SetupFieldStatus
    capo_status: SetupFieldStatus
    instruction_ids: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)


class EvidenceRef(BaseModel):
    """where one observation came from. original sources stay listed even after a choice."""

    source: SourceType
    kind: str
    ref: str
    t: float | None = None
    quote: str | None = None
    score: float | None = None


class Conflict(BaseModel):
    kind: str
    description: str
    t: float | None = None
    instruction_ids: list[str] = Field(default_factory=list)
    evidence: list[EvidenceRef] = Field(default_factory=list)


class MissingEvidence(BaseModel):
    source: str
    reason: str
    t: float | None = None


class UserCorrection(BaseModel):
    """a later user edit. original model observations stay in the record."""

    id: str
    kind: Literal["tuning", "capo", "note_position"]
    t_start: float
    t_end: float
    source: Literal["user_corrected"] = "user_corrected"
    tuning_name: str | None = None
    tuning_open_midi: list[int] | None = None
    capo_fret: int | None = None
    string: int | None = None
    fret: int | None = None
    pitch_midi: int | None = None
    note: str | None = None


class RankedPosition(BaseModel):
    string: int
    fret: int
    rank: int
    score: float
    reasons: list[str] = Field(default_factory=list)
    evidence: list[EvidenceRef] = Field(default_factory=list)


class NoteDecision(BaseModel):
    start: float
    end: float
    pitch_midi: int
    amplitude: float
    chosen_string: int | None = None
    chosen_fret: int | None = None
    candidates: list[RankedPosition] = Field(default_factory=list)
    margin: float | None = None
    confidence: float = 0.0
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    evidence: list[EvidenceRef] = Field(default_factory=list)


class ValidationIssue(BaseModel):
    description: str
    t: float | None = None
    string: int | None = None
    fret: int | None = None


class ValidationResult(BaseModel):
    ok: bool = True
    issues: list[ValidationIssue] = Field(default_factory=list)


class ReconciliationResult(BaseModel):
    schema_version: str = RECONCILIATION_SCHEMA_VERSION
    ir_schema_version: str = IR_SCHEMA_VERSION
    evidence: list[EvidenceRef] = Field(default_factory=list)
    missing_evidence: list[MissingEvidence] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    notes: list[NoteDecision] = Field(default_factory=list)
    confidence: float = 0.0
    confidence_calibrated: bool = False
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    validation: ValidationResult = Field(default_factory=ValidationResult)
    arrangement: TabArrangement | None = None
    user_correction_ids: list[str] = Field(default_factory=list)
    vision_used_for_ranking: bool = False
    warnings: list[str] = Field(default_factory=list)


class AnalysisIR(BaseModel):
    ir_schema_version: str = IR_SCHEMA_VERSION
    media: MediaInfo
    status: Literal["completed", "completed_with_warnings", "failed"] = "failed"
    pipelines: dict[str, PipelineRun]
    transcript: Transcript | None = None
    instructions: list[Instruction] = Field(default_factory=list)
    rejected_extractions: list[str] = Field(default_factory=list)
    notes: list[NoteEvent] = Field(default_factory=list)
    tempo_bpm: float | None = None
    beat_times: list[float] = Field(default_factory=list)
    chords: list[ChordEstimate] = Field(default_factory=list)
    vision_frames: list[VisionFrame] = Field(default_factory=list)
    tuning: ResolvedTuning | None = None
    capo: ResolvedCapo | None = None
    setup_windows: list[SetupWindow] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    arrangement: TabArrangement | None = None
    reconciliation: ReconciliationResult | None = None
    warnings: list[str] = Field(default_factory=list)
