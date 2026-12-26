"""first note-transcription metrics. scores stay uncalibrated until a real benchmark exists."""

from dataclasses import dataclass

from app.ai.interfaces import NoteEvent

DEFAULT_ONSET_TOLERANCE = 0.05


@dataclass
class NoteMetrics:
    precision: float
    recall: float
    f1: float
    matched: int
    predicted: int
    reference: int


def _matches(pred: NoteEvent, ref: NoteEvent, onset_tolerance: float) -> bool:
    return pred.pitch_midi == ref.pitch_midi and abs(pred.start - ref.start) <= onset_tolerance


def note_onset_metrics(
    predicted: list[NoteEvent],
    reference: list[NoteEvent],
    *,
    onset_tolerance: float = DEFAULT_ONSET_TOLERANCE,
) -> NoteMetrics:
    unused = list(reference)
    matched = 0
    for pred in predicted:
        hit = next((ref for ref in unused if _matches(pred, ref, onset_tolerance)), None)
        if hit is None:
            continue
        unused.remove(hit)
        matched += 1
    precision = matched / len(predicted) if predicted else 0.0
    recall = matched / len(reference) if reference else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if precision + recall else 0.0
    return NoteMetrics(
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        matched=matched,
        predicted=len(predicted),
        reference=len(reference),
    )
