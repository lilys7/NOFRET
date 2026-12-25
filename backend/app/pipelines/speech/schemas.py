"""strict schema for llm extraction output.

the llm only reports what was said. string references stay verbatim and are converted to
string numbers by deterministic code, so the model cannot confuse string numbering.

validation accepts omitted value fields (they default to none). what the model is asked to
write is a smaller per-type json schema from `generation_schema()`. a null-filled object with
17 keys costs far more output tokens than the few fields an instruction actually needs.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.pipelines.ir import InstructionType

TECHNIQUE = Literal[
    "hammer_on", "pull_off", "slide", "bend", "mute", "harmonic", "palm_mute", "vibrato"
]
FINGER = Literal["index", "middle", "ring", "pinky", "thumb"]


class ExtractedInstruction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: InstructionType
    segment_id: int = Field(description="id of the transcript segment containing the statement")
    evidence: str = Field(
        min_length=3,
        max_length=200,
        description="exact quote from that segment supporting this instruction",
    )
    explicit: bool = Field(description="true only if the instructor directly states it")
    chord: str | None = Field(
        default=None, max_length=12, description="chord symbol, e.g. Dsus2, F#m7, G/B"
    )
    chords: list[str] | None = Field(
        default=None, max_length=16, description="chord progression in order"
    )
    tuning_name: str | None = Field(default=None, description="e.g. 'drop D', 'DADGAD'")
    tuning_notes: list[str] | None = Field(
        default=None,
        min_length=6,
        max_length=6,
        description="six note names from lowest (6th) to highest (1st) string",
    )
    capo_fret: int | None = Field(default=None, ge=0, le=12)
    string_ref: str | None = Field(
        default=None,
        max_length=40,
        description="the instructor's exact words for the string, e.g. 'high E'",
    )
    fret: int | None = Field(default=None, ge=0, le=24)
    finger: FINGER | None = None
    technique: TECHNIQUE | None = None
    section: str | None = Field(
        default=None, max_length=30, description="e.g. intro, verse, chorus, bridge"
    )
    pattern: str | None = Field(
        default=None, max_length=60, description="picking/strumming pattern as described"
    )
    tempo_bpm: float | None = Field(default=None, gt=0, le=400)

    @field_validator("*", mode="before")
    @classmethod
    def _empty_words_are_missing(cls, value: Any) -> Any:
        """small models write "null" as text; treat it as a missing value."""
        if isinstance(value, str) and value.strip().lower() in _EMPTY_WORDS:
            return None
        return value


_EMPTY_WORDS = {"null", "none", "", "n/a"}


class ExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instructions: list[ExtractedInstruction]


# value fields each instruction type may carry (anything else is dropped in extractor.py)
ALLOWED_VALUES: dict[str, tuple[str, ...]] = {
    "tuning": ("tuning_name", "tuning_notes"),
    "capo": ("capo_fret",),
    "chord": ("chord",),
    "chord_progression": ("chords",),
    "finger_placement": ("string_ref", "fret", "finger", "chord"),
    "technique": ("technique", "string_ref", "fret", "finger"),
    "section": ("section",),
    "picking_pattern": ("pattern",),
    "strumming_pattern": ("pattern",),
    "tempo": ("tempo_bpm",),
    "other": (),
}

# value fields the model must write for each type. if it omits one, the item is invalid
# and the chunk is retried, so the decoder cannot silently emit an empty instruction.
REQUIRED_VALUES: dict[str, tuple[str, ...]] = {
    "tuning": ("tuning_name",),
    "capo": ("capo_fret",),
    "chord": ("chord",),
    "chord_progression": ("chords",),
    "finger_placement": ("string_ref", "fret"),
    "technique": ("technique",),
    "section": ("section",),
    "picking_pattern": ("pattern",),
    "strumming_pattern": ("pattern",),
    "tempo": ("tempo_bpm",),
    "other": (),
}


def _non_null(prop: dict[str, Any]) -> dict[str, Any]:
    """strip the `| None` branch from a pydantic property schema, keeping its description."""
    if "anyOf" in prop:
        branches = [b for b in prop["anyOf"] if b.get("type") != "null"]
        schema = dict(branches[0])
    else:
        schema = dict(prop)
    if "description" in prop:
        schema["description"] = prop["description"]
    return schema


# cap on items per llm call; stops the model from looping on repeated entries
MAX_ITEMS_PER_CHUNK = 12


def generation_schema() -> dict[str, Any]:
    """json schema sent to the llm: one object shape per instruction type.

    each shape lists only the keys that type uses, and every listed key is non-null. the llm
    therefore cannot emit empty or irrelevant fields, and it writes far fewer tokens.
    """
    props = ExtractedInstruction.model_json_schema()["properties"]
    branches: list[dict[str, Any]] = []
    for kind in ALLOWED_VALUES:
        shape: dict[str, Any] = {
            "type": {"enum": [kind]},
            "segment_id": _non_null(props["segment_id"]),
            "evidence": _non_null(props["evidence"]),
            "explicit": _non_null(props["explicit"]),
        }
        for name in ALLOWED_VALUES[kind]:
            shape[name] = _non_null(props[name])
        branches.append(
            {
                "type": "object",
                "properties": shape,
                "required": ["type", "segment_id", "evidence", "explicit", *REQUIRED_VALUES[kind]],
                "additionalProperties": False,
            }
        )
    return {
        "type": "object",
        "properties": {
            "instructions": {
                "type": "array",
                "items": {"anyOf": branches},
                "maxItems": MAX_ITEMS_PER_CHUNK,
            }
        },
        "required": ["instructions"],
        "additionalProperties": False,
    }
