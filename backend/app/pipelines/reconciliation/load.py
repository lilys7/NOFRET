"""rebuild reconciliation inputs from stored observations."""

from typing import Any

from app.ai.interfaces import NoteEvent
from app.pipelines.ir import ChordEstimate, Instruction, UserCorrection, VisionFrame


def instruction_from_payload(
    payload: dict[str, Any], fallback: dict[str, Any]
) -> Instruction | None:
    data = dict(payload or {})
    for key, value in fallback.items():
        data.setdefault(key, value)
    try:
        return Instruction.model_validate(data)
    except ValueError:
        return None


def vision_frame_from_payload(payload: dict[str, Any]) -> VisionFrame | None:
    try:
        return VisionFrame.model_validate(payload)
    except ValueError:
        return None


def correction_from_row(
    correction_id: str, kind: str, t_start: float, t_end: float, payload: dict[str, Any]
) -> UserCorrection | None:
    data = dict(payload or {})
    data.setdefault("id", correction_id)
    data.setdefault("kind", kind)
    data.setdefault("t_start", t_start)
    data.setdefault("t_end", t_end)
    try:
        return UserCorrection.model_validate(data)
    except ValueError:
        return None


def note_from_row(start: float, end: float, pitch_midi: int, amplitude: float) -> NoteEvent:
    return NoteEvent(start=start, end=end, pitch_midi=pitch_midi, amplitude=amplitude)


def chord_from_row(start: float, end: float, label: str, score: float) -> ChordEstimate:
    return ChordEstimate(start=start, end=end, label=label, score=score)
