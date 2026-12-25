"""fingering optimization over note sequences.

notes are grouped into simultaneous events, every playable string assignment is enumerated,
and a viterbi pass picks the lowest-cost path. evidence (stated finger placements, vision,
user corrections) lowers the cost of matching positions, so the result follows the
instructor rather than the easiest shape.
"""

from dataclasses import dataclass, field
from itertools import pairwise, product

from app.music.chords import FRETTING_FINGERS, fingers_needed
from app.music.fretboard import DEFAULT_MAX_FRET, FretPosition, positions_for_pitch
from app.music.tuning import Tuning

MAX_NOTES_PER_GROUP = 6
BEAM_WIDTH = 64
MAX_OPTIONS_PER_GROUP = 40


@dataclass(frozen=True)
class NoteIn:
    start: float
    end: float
    pitch_midi: int
    amplitude: float = 1.0


@dataclass(frozen=True)
class PositionEvidence:
    """a position supported by some source in a time window."""

    start: float
    end: float
    position: FretPosition
    weight: float = 1.0
    source: str = "unknown"


@dataclass(frozen=True)
class FingeringWeights:
    span: float = 1.0
    shift: float = 0.6
    high_fret: float = 0.05
    open_string_bonus: float = 0.3
    evidence_bonus: float = 3.0
    string_skip: float = 0.1


@dataclass
class AssignedNote:
    note: NoteIn
    position: FretPosition


@dataclass
class FingeringResult:
    assigned: list[AssignedNote]
    dropped: list[NoteIn] = field(default_factory=list)
    unplayable: list[NoteIn] = field(default_factory=list)
    total_cost: float = 0.0


def group_simultaneous(notes: list[NoteIn], window: float = 0.035) -> list[list[NoteIn]]:
    groups: list[list[NoteIn]] = []
    for note in sorted(notes, key=lambda n: (n.start, n.pitch_midi)):
        if groups and note.start - groups[-1][0].start <= window:
            groups[-1].append(note)
        else:
            groups.append([note])
    return groups


def _assignments(
    group: list[NoteIn], tuning: Tuning, capo: int, max_fret: int, max_span: int
) -> list[tuple[FretPosition, ...]]:
    options = [positions_for_pitch(n.pitch_midi, tuning, capo, max_fret) for n in group]
    result = []
    for combo in product(*options):
        strings = [p.string for p in combo]
        if len(set(strings)) != len(strings):
            continue
        fretted = [p.fret for p in combo if p.fret > 0]
        if fretted and max(fretted) - min(fretted) + 1 > max_span:
            continue
        if fingers_needed(list(combo))[0] > FRETTING_FINGERS:
            continue
        result.append(combo)
    return result


def _reduce_group(
    group: list[NoteIn], tuning: Tuning, capo: int, max_fret: int, max_span: int
) -> tuple[list[NoteIn], list[tuple[FretPosition, ...]], list[NoteIn]]:
    """drop the quietest notes until the group is playable; returns kept, options, dropped."""
    by_loudness = sorted(group, key=lambda n: (-n.amplitude, n.pitch_midi))
    kept, dropped = by_loudness[:MAX_NOTES_PER_GROUP], by_loudness[MAX_NOTES_PER_GROUP:]
    while kept:
        options = _assignments(kept, tuning, capo, max_fret, max_span)
        if options:
            return kept, options, dropped
        dropped.append(kept.pop())
    return [], [], dropped


def _hand_position(combo: tuple[FretPosition, ...]) -> float | None:
    fretted = [p.fret for p in combo if p.fret > 0]
    return sum(fretted) / len(fretted) if fretted else None


def _local_cost(
    combo: tuple[FretPosition, ...],
    group: list[NoteIn],
    evidence: list[PositionEvidence],
    w: FingeringWeights,
) -> float:
    fretted = [p.fret for p in combo if p.fret > 0]
    cost = 0.0
    if fretted:
        cost += w.span * (max(fretted) - min(fretted))
        cost += w.high_fret * max(fretted)
    cost -= w.open_string_bonus * sum(1 for p in combo if p.fret == 0)
    strings = sorted(p.string for p in combo)
    cost += w.string_skip * sum(b - a - 1 for a, b in pairwise(strings))
    t = group[0].start
    for ev in evidence:
        if ev.start <= t <= ev.end and ev.position in combo:
            cost -= w.evidence_bonus * ev.weight
    return cost


def _transition_cost(
    prev: tuple[FretPosition, ...] | None, cur: tuple[FretPosition, ...], w: FingeringWeights
) -> float:
    if prev is None:
        return 0.0
    a, b = _hand_position(prev), _hand_position(cur)
    if a is None or b is None:
        return 0.0
    return w.shift * abs(a - b)


def optimize_fingering(
    notes: list[NoteIn],
    tuning: Tuning,
    capo: int = 0,
    *,
    evidence: list[PositionEvidence] | None = None,
    weights: FingeringWeights | None = None,
    max_fret: int = DEFAULT_MAX_FRET,
    max_span: int = 4,
) -> FingeringResult:
    evidence = evidence or []
    w = weights or FingeringWeights()
    groups: list[list[NoteIn]] = []
    options: list[list[tuple[FretPosition, ...]]] = []
    dropped: list[NoteIn] = []
    unplayable: list[NoteIn] = []
    for group in group_simultaneous(notes):
        kept, opts, lost = _reduce_group(group, tuning, capo, max_fret, max_span)
        for n in lost:
            # no position at all means out of range; otherwise dropped for playability
            if positions_for_pitch(n.pitch_midi, tuning, capo, max_fret):
                dropped.append(n)
            else:
                unplayable.append(n)
        if kept:
            ranked = sorted(opts, key=lambda c: (_local_cost(c, kept, evidence, w), c))
            groups.append(kept)
            options.append(ranked[:MAX_OPTIONS_PER_GROUP])

    if not groups:
        return FingeringResult([], dropped, unplayable)

    # viterbi with a beam; ties break on the position tuple so results are deterministic
    beam: list[tuple[float, tuple[FretPosition, ...], list[int]]] = []
    for i, combo in enumerate(options[0]):
        beam.append((_local_cost(combo, groups[0], evidence, w), combo, [i]))
    beam = sorted(beam, key=lambda b: (b[0], b[1]))[:BEAM_WIDTH]
    for g in range(1, len(groups)):
        best: dict[tuple[FretPosition, ...], tuple[float, tuple[FretPosition, ...], list[int]]] = {}
        for j, combo in enumerate(options[g]):
            local = _local_cost(combo, groups[g], evidence, w)
            for cost, prev, path in beam:
                total = cost + local + _transition_cost(prev, combo, w)
                cur = best.get(combo)
                if cur is None or (total, prev) < (cur[0], cur[1]):
                    best[combo] = (total, prev, [*path, j])
        beam = sorted(
            ((c, combo, path) for combo, (c, _p, path) in best.items()),
            key=lambda b: (b[0], b[1]),
        )[:BEAM_WIDTH]

    total_cost, _, path = beam[0]
    assigned: list[AssignedNote] = []
    for group, opts, idx in zip(groups, options, path, strict=True):
        ordered = list(zip(group, opts[idx], strict=True))
        assigned.extend(AssignedNote(n, p) for n, p in ordered)
    assigned.sort(key=lambda a: (a.note.start, -a.position.string))
    return FingeringResult(assigned, dropped, unplayable, round(total_cost, 4))
