"""rank every playable string and fret for each detected note."""

from app.ai.interfaces import NoteEvent
from app.music.fingering import PositionEvidence
from app.music.fretboard import FretPosition, positions_for_pitch
from app.music.tuning import Tuning
from app.pipelines.ir import EvidenceRef, RankedPosition, SetupWindow, SourceType
from app.pipelines.setup import window_at

LOW_MARGIN = 0.12
_SOURCES: set[str] = {
    "transcript_explicit",
    "transcript_inferred",
    "audio_detected",
    "vision_detected",
    "music_theory_inferred",
    "user_corrected",
    "assumed_default",
}


def _source(value: str) -> SourceType:
    if value in _SOURCES:
        return value  # type: ignore[return-value]
    return "music_theory_inferred"


def _evidence_for(
    position: FretPosition, t: float, evidence: list[PositionEvidence]
) -> list[PositionEvidence]:
    return [item for item in evidence if item.start <= t <= item.end and item.position == position]


def rank_note(
    note: NoteEvent,
    window: SetupWindow,
    evidence: list[PositionEvidence],
) -> list[RankedPosition]:
    tuning = Tuning(window.tuning_name, tuple(window.tuning_open_midi))
    positions = positions_for_pitch(note.pitch_midi, tuning, window.capo)
    ranked: list[tuple[float, FretPosition, list[str], list[EvidenceRef]]] = []
    for position in positions:
        reasons = ["playable in the tuning and capo for this timestamp"]
        refs: list[EvidenceRef] = [
            EvidenceRef(
                source="music_theory_inferred",
                kind="candidate",
                ref=f"s{position.string}f{position.fret}",
                t=note.start,
            )
        ]
        score = 1.0 - 0.02 * position.fret
        if position.fret == 0:
            score += 0.05
            reasons.append("open string")
        matches = _evidence_for(position, note.start, evidence)
        for item in matches:
            score += 0.35 * item.weight
            reasons.append(f"matches {item.source} placement")
            refs.append(
                EvidenceRef(
                    source=_source(item.source),
                    kind="placement",
                    ref=f"s{position.string}f{position.fret}",
                    t=note.start,
                    score=item.weight,
                )
            )
        ranked.append((round(score, 4), position, reasons, refs))
    ranked.sort(key=lambda item: (-item[0], item[1].string, item[1].fret))
    return [
        RankedPosition(
            string=position.string,
            fret=position.fret,
            rank=index + 1,
            score=score,
            reasons=reasons,
            evidence=refs,
        )
        for index, (score, position, reasons, refs) in enumerate(ranked)
    ]


def rank_notes(
    notes: list[NoteEvent],
    windows: list[SetupWindow],
    evidence: list[PositionEvidence],
) -> list[tuple[NoteEvent, SetupWindow, list[RankedPosition]]]:
    ranked = []
    for note in notes:
        window = window_at(windows, note.start)
        ranked.append((note, window, rank_note(note, window, evidence)))
    return ranked
