"""combine pipeline observations into a tuning, capo and arrangement, keeping all conflicts."""

from app.ai.interfaces import NoteEvent
from app.music.chords import InvalidChordError, parse_chord
from app.music.fingering import (
    AssignedNote,
    FingeringResult,
    NoteIn,
    PositionEvidence,
    optimize_fingering,
)
from app.music.fretboard import FretPosition, playable_range
from app.music.tab import TabArrangement, build_arrangement
from app.music.tuning import Tuning
from app.pipelines.ir import (
    ChordEstimate,
    Conflict,
    Instruction,
    ResolvedCapo,
    ResolvedTuning,
    SetupWindow,
)
from app.pipelines.setup import (
    build_setup_timeline,
    summarize_setup,
    tuning_from_window,
    window_at,
)

# how long a stated finger placement is treated as evidence after it is said
PLACEMENT_EVIDENCE_SECONDS = 15.0
# share of notes allowed below the lowest open string before flagging a tuning/capo conflict
LOW_NOTE_TOLERANCE = 0.02
CHORD_MATCH_WINDOW = 8.0


def resolve_tuning(
    instructions: list[Instruction],
) -> tuple[ResolvedTuning, Tuning, list[Conflict]]:
    windows, conflicts = build_setup_timeline(instructions)
    resolved, tuning, _capo = summarize_setup(windows, instructions)
    return resolved, tuning, [c for c in conflicts if c.kind == "tuning"]


def resolve_capo(instructions: list[Instruction]) -> tuple[ResolvedCapo, list[Conflict]]:
    windows, conflicts = build_setup_timeline(instructions)
    _tuning, _t, capo = summarize_setup(windows, instructions)
    return capo, [c for c in conflicts if c.kind == "capo"]


def notes_in_window(notes: list[NoteEvent], window: SetupWindow, last: bool) -> list[NoteEvent]:
    if last:
        return [n for n in notes if n.start >= window.start]
    return [n for n in notes if window.start <= n.start < window.end]


def audio_range_conflicts(notes: list[NoteEvent], tuning: Tuning, capo: int) -> list[Conflict]:
    if not notes:
        return []
    lowest, _ = playable_range(tuning, capo)
    below = [n for n in notes if n.pitch_midi < lowest]
    if len(below) / len(notes) <= LOW_NOTE_TOLERANCE:
        return []
    return [
        Conflict(
            kind="tuning_audio_range",
            description=(
                f"{len(below)} of {len(notes)} detected notes are below the lowest open string "
                f"({lowest}) for tuning {tuning.name} with capo {capo}; the tuning or capo may be "
                "wrong, or another instrument may be present"
            ),
            t=below[0].start,
        )
    ]


def audio_range_conflicts_for_timeline(
    notes: list[NoteEvent], windows: list[SetupWindow]
) -> list[Conflict]:
    conflicts: list[Conflict] = []
    for index, window in enumerate(windows):
        window_notes = notes_in_window(notes, window, last=index == len(windows) - 1)
        conflicts.extend(
            audio_range_conflicts(window_notes, tuning_from_window(window), window.capo)
        )
    return conflicts


def chord_conflicts(
    instructions: list[Instruction],
    audio_chords: list[ChordEstimate],
    capo: int,
    windows: list[SetupWindow] | None = None,
) -> list[Conflict]:
    """compare stated chord shapes (relative to the capo) with audio chords (sounding pitch)."""
    conflicts = []
    for inst in instructions:
        if inst.type != "chord" or not inst.chord or not inst.chord_valid:
            continue
        active_capo = window_at(windows, inst.t_start).capo if windows else capo
        try:
            sounding = parse_chord(inst.chord).transpose(active_capo)
        except InvalidChordError:
            continue
        nearby = [
            c
            for c in audio_chords
            if c.start <= inst.t_end + CHORD_MATCH_WINDOW and c.end >= inst.t_start
        ]
        if not nearby:
            continue
        roots = set()
        for c in nearby:
            try:
                roots.add(parse_chord(c.label).root_pc)
            except InvalidChordError:
                continue
        if roots and sounding.root_pc not in roots:
            conflicts.append(
                Conflict(
                    kind="chord",
                    description=(
                        f"instructor names {inst.chord} (sounds as {sounding.symbol} with capo "
                        f"{active_capo}); audio suggests "
                        f"{', '.join(sorted(c.label for c in nearby))}"
                    ),
                    t=inst.t_start,
                    instruction_ids=[inst.id],
                )
            )
    return conflicts


def placement_evidence(instructions: list[Instruction]) -> list[PositionEvidence]:
    """stated finger placements with one clear string and a fret. frets are taken as
    relative to the capo, which is how instructors normally count them."""
    evidence = []
    for inst in instructions:
        if (
            inst.type == "finger_placement"
            and inst.fret is not None
            and len(inst.string_numbers) == 1
            and not inst.string_ambiguous
        ):
            evidence.append(
                PositionEvidence(
                    start=inst.t_start,
                    end=inst.t_end + PLACEMENT_EVIDENCE_SECONDS,
                    position=FretPosition(inst.string_numbers[0], inst.fret),
                    weight=1.0 if inst.source == "transcript_explicit" else 0.5,
                    source=inst.source,
                )
            )
    return evidence


def _finger_windows(
    notes: list[NoteEvent],
    windows: list[SetupWindow],
    evidence: list[PositionEvidence],
) -> FingeringResult:
    assigned: list[AssignedNote] = []
    dropped: list[NoteIn] = []
    unplayable: list[NoteIn] = []
    for index, window in enumerate(windows):
        last = index == len(windows) - 1
        window_notes = notes_in_window(notes, window, last=last)
        window_evidence = [
            item
            for item in evidence
            if item.end > window.start and item.start < (window.end if not last else float("inf"))
        ]
        result = optimize_fingering(
            [NoteIn(n.start, n.end, n.pitch_midi, n.amplitude) for n in window_notes],
            tuning_from_window(window),
            window.capo,
            evidence=window_evidence,
        )
        assigned.extend(result.assigned)
        dropped.extend(result.dropped)
        unplayable.extend(result.unplayable)
    assigned.sort(key=lambda item: item.note.start)
    return FingeringResult(assigned, dropped, unplayable)


def build_tab(
    *,
    notes: list[NoteEvent],
    instructions: list[Instruction],
    tuning: Tuning,
    capo: int,
    beat_times: list[float],
    tempo_bpm: float | None,
    duration: float,
    audio_chords: list[ChordEstimate],
    speech_spans: list[tuple[float, float]],
    warnings: list[str],
    windows: list[SetupWindow] | None = None,
    extra_evidence: list[PositionEvidence] | None = None,
) -> TabArrangement:
    timeline = windows or [
        SetupWindow(
            start=0.0,
            end=duration,
            tuning_name=tuning.name,
            tuning_open_midi=list(tuning.open_midi),
            capo=capo,
            tuning_status="stated",
            capo_status="stated" if capo else "not_stated",
        )
    ]
    evidence = [*placement_evidence(instructions), *(extra_evidence or [])]
    result = _finger_windows(notes, timeline, evidence)
    tab_warnings = list(warnings)
    if result.unplayable:
        tab_warnings.append(
            f"{len(result.unplayable)} detected notes are outside the playable range "
            "and were omitted"
        )
    if result.dropped:
        tab_warnings.append(
            f"{len(result.dropped)} quieter notes were dropped from unplayable note clusters"
        )
    sections = [(i.section, i.t_start) for i in instructions if i.type == "section" and i.section]
    arrangement = build_arrangement(
        result.assigned,
        tuning,
        capo,
        beat_times=beat_times,
        tempo_bpm=tempo_bpm,
        end_time=duration,
        sections=sections,
        chord_labels=[(c.start, c.end, c.label) for c in audio_chords],
        warnings=tab_warnings,
        setup_windows=timeline,
    )
    # speech harmonics can be detected as notes, so measures overlapping speech get reviewed
    for section in arrangement.sections:
        for m in section.measures:
            if m.notes and any(s < m.end and e > m.start for s, e in speech_spans):
                m.needs_review = True
                m.review_reasons.append("instructor speech overlaps this measure")
    return arrangement
