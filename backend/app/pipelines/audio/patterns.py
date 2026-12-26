"""detect repeated pitch patterns in a note sequence."""

from pydantic import BaseModel, Field

from app.ai.interfaces import NoteEvent

MIN_PATTERN_NOTES = 3
MAX_PATTERN_NOTES = 8
ONSET_CLUSTER_SECONDS = 0.05


class RepeatedPattern(BaseModel):
    pitches: list[int]
    starts: list[float] = Field(default_factory=list)
    occurrences: int = 1


def _melody(notes: list[NoteEvent]) -> list[tuple[float, int]]:
    """keep the loudest note in each onset cluster so patterns follow the main line."""
    ordered = sorted(notes, key=lambda note: (note.start, -note.amplitude, note.pitch_midi))
    melody: list[tuple[float, int]] = []
    for note in ordered:
        if melody and abs(note.start - melody[-1][0]) <= ONSET_CLUSTER_SECONDS:
            continue
        melody.append((note.start, note.pitch_midi))
    return melody


def detect_repeated_patterns(notes: list[NoteEvent]) -> list[RepeatedPattern]:
    melody = _melody(notes)
    if len(melody) < MIN_PATTERN_NOTES * 2:
        return []
    found: dict[tuple[int, ...], list[float]] = {}
    pitches = [pitch for _start, pitch in melody]
    starts = [start for start, _pitch in melody]
    max_len = min(MAX_PATTERN_NOTES, len(pitches) // 2)
    for length in range(MIN_PATTERN_NOTES, max_len + 1):
        for index in range(0, len(pitches) - length + 1):
            key = tuple(pitches[index : index + length])
            found.setdefault(key, []).append(starts[index])
    patterns = [
        RepeatedPattern(pitches=list(key), starts=times, occurrences=len(times))
        for key, times in found.items()
        if len(times) >= 2
    ]
    patterns.sort(key=lambda item: (-item.occurrences, -len(item.pitches), item.starts[0]))
    return patterns[:20]
