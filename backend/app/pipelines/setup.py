"""carry-forward timeline of tuning and capo statements.

a missed statement never invents a change. the last caught setup stays in effect until a
later statement updates it.
"""

from collections import defaultdict

from app.music.tuning import STANDARD, Tuning
from app.pipelines.ir import (
    Candidate,
    Conflict,
    Instruction,
    ResolvedCapo,
    ResolvedTuning,
    SetupWindow,
)

# same-segment copies from rules and the llm count as one statement
_DEDUPE_SECONDS = 2.0


def _tuning_key(open_midi: list[int] | tuple[int, ...]) -> tuple[int, ...]:
    return tuple(open_midi)


def ranked_candidates(groups: dict[str, list[Instruction]]) -> list[Candidate]:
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


def _setup_events(instructions: list[Instruction]) -> tuple[list[Instruction], list[Conflict]]:
    chosen: list[Instruction] = []
    conflicts: list[Conflict] = []
    groups: dict[tuple[int, str], list[Instruction]] = defaultdict(list)
    for inst in instructions:
        if inst.type == "capo" and inst.capo_fret is not None:
            groups[(inst.segment_id, "capo")].append(inst)
        elif inst.type == "tuning" and inst.tuning_open_midi:
            groups[(inst.segment_id, "tuning")].append(inst)
    for (segment_id, kind), items in groups.items():
        items = sorted(items, key=lambda i: (0 if i.method == "rule" else 1, i.t_start, i.id))
        pick = items[0]
        values = {
            str(i.capo_fret) if kind == "capo" else ",".join(map(str, i.tuning_open_midi or []))
            for i in items
        }
        if len(values) > 1:
            conflicts.append(
                Conflict(
                    kind=kind,
                    description=(
                        f"segment {segment_id} has disagreeing {kind} statements: "
                        + ", ".join(sorted(values))
                    ),
                    t=pick.t_start,
                    instruction_ids=[i.id for i in items],
                )
            )
        chosen.append(pick)
    chosen.sort(key=lambda i: (i.t_start, 0 if i.type == "tuning" else 1, i.id))
    return _collapse_near_duplicates(chosen), conflicts


def _collapse_near_duplicates(events: list[Instruction]) -> list[Instruction]:
    kept: list[Instruction] = []
    for event in events:
        duplicate = next(
            (
                prev
                for prev in reversed(kept)
                if prev.type == event.type
                and abs(prev.t_start - event.t_start) <= _DEDUPE_SECONDS
                and _same_value(prev, event)
            ),
            None,
        )
        if duplicate is None:
            kept.append(event)
    return kept


def _same_value(left: Instruction, right: Instruction) -> bool:
    if left.type == "capo":
        return left.capo_fret == right.capo_fret
    return _tuning_key(left.tuning_open_midi or []) == _tuning_key(right.tuning_open_midi or [])


def _span(instructions: list[Instruction], duration: float | None) -> float:
    ends = [i.t_end for i in instructions] + [i.t_start for i in instructions]
    longest = max(ends, default=0.0)
    if duration is None or duration <= 0:
        return longest
    return max(duration, longest)


def build_setup_timeline(
    instructions: list[Instruction], duration: float | None = None
) -> tuple[list[SetupWindow], list[Conflict]]:
    events, conflicts = _setup_events(instructions)
    end = _span(instructions, duration)
    windows = [
        SetupWindow(
            start=0.0,
            end=end,
            tuning_name=STANDARD.name,
            tuning_open_midi=list(STANDARD.open_midi),
            capo=0,
            tuning_status="assumed_default",
            capo_status="not_stated",
        )
    ]
    for event in events:
        current = windows[-1]
        changed = _apply_would_change(current, event)
        if event.t_start > current.start and changed:
            current.end = event.t_start
            windows.append(
                current.model_copy(
                    update={
                        "start": event.t_start,
                        "end": end,
                        "tuning_status": "carried"
                        if current.tuning_status != "assumed_default"
                        else "assumed_default",
                        "capo_status": "carried"
                        if current.capo_status != "not_stated"
                        else "not_stated",
                        "instruction_ids": [],
                        "evidence": [],
                    }
                )
            )
            current = windows[-1]
        _apply_event(current, event)
    for window in windows:
        window.start = round(window.start, 3)
        window.end = round(window.end, 3)
    return [w for w in windows if w.end > w.start] or windows[:1], conflicts + _timeline_conflicts(
        events
    )


def _apply_would_change(window: SetupWindow, event: Instruction) -> bool:
    if event.type == "capo":
        return event.capo_fret != window.capo or window.capo_status == "not_stated"
    return (
        _tuning_key(event.tuning_open_midi or []) != _tuning_key(window.tuning_open_midi)
        or window.tuning_status == "assumed_default"
    )


def _apply_event(window: SetupWindow, event: Instruction) -> None:
    if event.type == "capo" and event.capo_fret is not None:
        window.capo = event.capo_fret
        window.capo_status = "stated"
    elif event.type == "tuning" and event.tuning_open_midi:
        window.tuning_name = event.tuning_name or "custom"
        window.tuning_open_midi = list(event.tuning_open_midi)
        window.tuning_status = "stated"
    if event.id not in window.instruction_ids:
        window.instruction_ids.append(event.id)
    if event.evidence and event.evidence not in window.evidence:
        window.evidence.append(event.evidence)


def _timeline_conflicts(events: list[Instruction]) -> list[Conflict]:
    conflicts: list[Conflict] = []
    capo_values = sorted({str(e.capo_fret) for e in events if e.type == "capo"})
    tuning_values = sorted(
        {
            f"{e.tuning_name or 'custom'} ({','.join(map(str, e.tuning_open_midi or []))})"
            for e in events
            if e.type == "tuning"
        }
    )
    if len(capo_values) > 1:
        conflicts.append(
            Conflict(
                kind="capo",
                description=(
                    "transcript mentions different capo positions: " + ", ".join(capo_values)
                ),
                instruction_ids=[e.id for e in events if e.type == "capo"],
            )
        )
    if len(tuning_values) > 1:
        conflicts.append(
            Conflict(
                kind="tuning",
                description="transcript mentions different tunings: " + ", ".join(tuning_values),
                instruction_ids=[e.id for e in events if e.type == "tuning"],
            )
        )
    return conflicts


def window_at(windows: list[SetupWindow], t: float) -> SetupWindow:
    for window in windows:
        if window.start <= t < window.end:
            return window
    return windows[-1]


def tuning_from_window(window: SetupWindow) -> Tuning:
    return Tuning(window.tuning_name, tuple(window.tuning_open_midi))


def _longest(windows: list[SetupWindow]) -> SetupWindow:
    return max(windows, key=lambda w: (w.end - w.start, -w.start))


def summarize_setup(
    windows: list[SetupWindow], instructions: list[Instruction]
) -> tuple[ResolvedTuning, Tuning, ResolvedCapo]:
    longest = _longest(windows)
    tuning = tuning_from_window(longest)
    capo_groups: dict[str, list[Instruction]] = defaultdict(list)
    tuning_groups: dict[str, list[Instruction]] = defaultdict(list)
    tunings: dict[str, Tuning] = {}
    for inst in instructions:
        if inst.type == "capo" and inst.capo_fret is not None:
            capo_groups[str(inst.capo_fret)].append(inst)
        elif inst.type == "tuning" and inst.tuning_open_midi:
            key = ",".join(map(str, inst.tuning_open_midi))
            tuning_groups[key].append(inst)
            tunings[key] = Tuning(inst.tuning_name or "custom", tuple(inst.tuning_open_midi))
    capo_cands = ranked_candidates(capo_groups) if capo_groups else []
    tuning_cands = ranked_candidates(tuning_groups) if tuning_groups else []
    for cand in tuning_cands:
        cand.value = f"{tunings[cand.value].name} ({cand.value})"
    if not tuning_groups:
        resolved_tuning = ResolvedTuning(
            name=tuning.name,
            open_midi=list(tuning.open_midi),
            status="assumed_default",
            candidates=[],
        )
    else:
        resolved_tuning = ResolvedTuning(
            name=tuning.name,
            open_midi=list(tuning.open_midi),
            status="conflicting" if len(tuning_groups) > 1 else "explicit",
            candidates=tuning_cands,
        )
    if not capo_groups:
        resolved_capo = ResolvedCapo(fret=longest.capo, status="not_stated", candidates=[])
    else:
        resolved_capo = ResolvedCapo(
            fret=longest.capo,
            status="conflicting" if len(capo_groups) > 1 else "explicit",
            candidates=capo_cands,
        )
    return resolved_tuning, tuning, resolved_capo
