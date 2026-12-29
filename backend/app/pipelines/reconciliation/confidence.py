"""uncalibrated confidence from audio score, candidate margin, and source agreement."""

from app.pipelines.ir import NoteDecision, RankedPosition
from app.pipelines.reconciliation.ranking import LOW_MARGIN


def note_confidence(
    amplitude: float,
    candidates: list[RankedPosition],
    chosen: RankedPosition | None,
) -> tuple[float, float | None, list[str]]:
    reasons: list[str] = []
    margin = None
    if len(candidates) >= 2:
        margin = round(candidates[0].score - candidates[1].score, 4)
    elif len(candidates) == 1:
        margin = candidates[0].score
    audio = max(0.0, min(1.0, amplitude))
    if margin is None:
        margin_term = 0.0
        reasons.append("no playable position for this pitch")
    elif len(candidates) == 1:
        margin_term = 0.8
    else:
        margin_term = max(0.0, min(1.0, margin / 0.4))
        if margin < LOW_MARGIN:
            reasons.append("top two fret positions are close in score")
    agreement = 0.6
    if chosen is not None and any("matches" in reason for reason in chosen.reasons):
        agreement = 1.0
    elif chosen is not None and chosen.rank > 1:
        agreement = 0.45
        reasons.append("sequence ranking chose a lower local candidate for continuity")
    confidence = round(0.5 * audio + 0.3 * margin_term + 0.2 * agreement, 4)
    if audio < 0.35:
        reasons.append("low note detection score")
    return confidence, margin, reasons


def arrangement_confidence(notes: list[NoteDecision]) -> float:
    if not notes:
        return 0.0
    return round(sum(item.confidence for item in notes) / len(notes), 4)
