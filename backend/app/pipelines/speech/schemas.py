"""strict schema for llm extraction output.

the llm only reports what was said. string references stay verbatim and are converted to
string numbers by deterministic code, so the model cannot confuse string numbering.

every field is required but nullable: constrained decoders (ollama, openai strict mode) only
force required keys, so optional fields would simply be skipped by the model.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.pipelines.ir import InstructionType


class ExtractedInstruction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: InstructionType
    segment_id: int = Field(description="id of the transcript segment containing the statement")
    evidence: str = Field(
        min_length=3, description="exact quote from that segment supporting this instruction"
    )
    explicit: bool = Field(description="true only if the instructor directly states it")
    chord: str | None = Field(description="chord symbol, e.g. Dsus2, F#m7, G/B")
    chords: list[str] | None = Field(description="chord progression in order")
    tuning_name: str | None = Field(description="e.g. 'drop D', 'DADGAD'")
    tuning_notes: list[str] | None = Field(
        description="six note names from lowest (6th) to highest (1st) string"
    )
    capo_fret: int | None = Field(ge=0, le=12)
    string_ref: str | None = Field(
        description="the instructor's exact words for the string, e.g. 'high E'"
    )
    fret: int | None = Field(ge=0, le=24)
    finger: Literal["index", "middle", "ring", "pinky", "thumb"] | None
    technique: (
        Literal[
            "hammer_on", "pull_off", "slide", "bend", "mute", "harmonic", "palm_mute", "vibrato"
        ]
        | None
    )
    section: str | None = Field(description="e.g. intro, verse, chorus, bridge")
    pattern: str | None = Field(description="picking/strumming pattern as described")
    tempo_bpm: float | None = Field(gt=0, le=400)


class ExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instructions: list[ExtractedInstruction]
