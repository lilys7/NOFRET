"""combine pipeline observations into a tuning, capo and arrangement, keeping all conflicts."""

from collections import defaultdict

from app.ai.interfaces import NoteEvent
from app.music.chords import InvalidChordError, parse_chord
from app.music.fingering import NoteIn, PositionEvidence, optimize_fingering
from app.music.fretboard import FretPosition, playable_range
from app.music.tab import TabArrangement, build_arrangement
from app.music.tuning import STANDARD, Tuning
from app.pipelines.ir import (
    Candidate,
    ChordEstimate,
    Conflict,
    Instruction,
    ResolvedCapo,
    ResolvedTuning,
)

# how long a stated finger placement is treated as evidence after it is said
PLACEMENT_EVIDENCE_SECONDS = 15.0
# share of notes allowed below the lowest open string before flagging a tuning/capo conflict
LOW_NOTE_TOLERANCE = 0.02
CHORD_MATCH_WINDOW = 8.0


def _ranked(groups: dict[str, list[Instruction]]) -> list[Candidate]:
    cands = [
        Candidate(
            value=value,
            source="transcript_explicit"
            if any(i.source == "transcript_explicit" for i in insts)
            else "transcript_inferred",
            instruction_ids=[i.id for i in insts],
            support=len({i.segment_id for i in insts}),
            first_seen=min(i.t_start for i in insts),
        )
        for value, insts in groups.items()
    ]
    return sorted(cands, key=lambda c: (-c.support, c.first_seen or 0.0, c.value))


def resolve_tuning(
    instructions: list[Instruction],
) -> tuple[ResolvedTuning, Tuning, list[Conflict]]:
    groups: dict[str, list[Instruction]] = defaultdict(list)
    tunings: dict[str, Tuning] = {}
    for inst in instructions:
        if inst.type == "tuning" and inst.tuning_open_midi:
            key = ",".join(map(str, inst.tuning_open_midi))
            groups[key].append(inst)
            tunings[key] = Tuning(inst.tuning_name or "custom", tuple(inst.tuning_open_midi))
    if not groups:
        resolved = ResolvedTuning(
            name=STANDARD.name, open_midi=list(STANDARD.open_midi), status="assumed_default"
        )
        return resolved, STANDARD, []
    cands = _ranked(groups)
    best = tunings[cands[0].value]
    for c in cands:
        c.value = f"{tunings[c.value].name} ({c.value})"
    conflicts = []
    if len(groups) > 1:
        conflicts.append(
            Conflict(
                kind="tuning",
                description="transcript mentions different tunings: "
                + ", ".join(c.value for c in cands),
                instruction_ids=[i for c in cands for i in c.instruction_ids],
            )
        )
    status = "conflicting" if conflicts else "explicit"
    return (
        ResolvedTuning(
            name=best.name, open_midi=list(best.open_midi), status=status, candidates=cands
        ),
        best,
        conflicts,
    )


def resolve_capo(instructions: list[Instruction]) -> tuple[ResolvedCapo, list[Conflict]]:
    groups: dict[str, list[Instruction]] = defaultdict(list)
    for inst in instructions:
        if inst.type == "capo" and inst.capo_fret is not None:
            groups[str(inst.capo_fret)].append(inst)
    if not groups:
        return ResolvedCapo(fret=0, status="not_stated"), []
    cands = _ranked(groups)
    conflicts = []
    if len(groups) > 1:
        conflicts.append(
            Conflict(
                kind="capo",
                description="transcript mentions different capo positions: "
                + ", ".join(c.value for c in cands),
                instruction_ids=[i for c in cands for i in c.instruction_ids],
            )
        )
    return (
        ResolvedCapo(
            fret=int(cands[0].value),
            status="conflicting" if conflicts else "explicit",
            candidates=cands,
        ),
        conflicts,
    )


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


def chord_conflicts(
    instructions: list[Instruction], audio_chords: list[ChordEstimate], capo: int
) -> list[Conflict]:
    """compare stated chord shapes (relative to the capo) with audio chords (sounding pitch)."""
    conflicts = []
    for inst in instructions:
        if inst.type != "chord" or not inst.chord or not inst.chord_valid:
            continue
        try:
            sounding = parse_chord(inst.chord).transpose(capo)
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
                        f"{capo}); audio suggests {', '.join(sorted(c.label for c in nearby))}"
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
) -> TabArrangement:
    result = optimize_fingering(
        [NoteIn(n.start, n.end, n.pitch_midi, n.amplitude) for n in notes],
        tuning,
        capo,
        evidence=placement_evidence(instructions),
    )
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
    )
    # speech harmonics can be detected as notes, so measures overlapping speech get reviewed
    for section in arrangement.sections:
        for m in section.measures:
            if m.notes and any(s < m.end and e > m.start for s, e in speech_spans):
                m.needs_review = True
                m.review_reasons.append("instructor speech overlaps this measure")
    return arrangement
