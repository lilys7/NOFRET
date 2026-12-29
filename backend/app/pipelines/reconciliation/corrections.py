"""apply user setup corrections on top of the spoken timeline.

original speech windows stay available to the caller. a correction changes the setup used
for mapping, and a disagreement is recorded as a conflict instead of deleting the speech.
"""

from itertools import pairwise

from app.music.tuning import PRESETS, Tuning
from app.pipelines.ir import Conflict, EvidenceRef, SetupWindow, UserCorrection
from app.pipelines.setup import window_at


def _tuning_from_correction(
    correction: UserCorrection, fallback: SetupWindow
) -> tuple[str, list[int]]:
    if correction.tuning_open_midi:
        name = correction.tuning_name or "custom"
        return name, list(correction.tuning_open_midi)
    if correction.tuning_name and correction.tuning_name in PRESETS:
        preset = PRESETS[correction.tuning_name]
        return preset.name, list(preset.open_midi)
    return fallback.tuning_name, list(fallback.tuning_open_midi)


def apply_setup_corrections(
    windows: list[SetupWindow],
    corrections: list[UserCorrection],
    duration: float,
) -> tuple[list[SetupWindow], list[Conflict]]:
    setup_corrections = [
        item
        for item in corrections
        if item.kind in {"tuning", "capo"} and item.t_end >= item.t_start
    ]
    if not setup_corrections or not windows:
        return windows, []

    cuts = {0.0, duration}
    for window in windows:
        cuts.add(window.start)
        cuts.add(window.end)
    for correction in setup_corrections:
        cuts.add(max(0.0, correction.t_start))
        cuts.add(min(duration, correction.t_end) if duration > 0 else correction.t_end)
    edges = sorted(t for t in cuts if 0.0 <= t <= max(duration, 0.0) or duration <= 0)
    if duration > 0 and edges[-1] < duration:
        edges.append(duration)

    out: list[SetupWindow] = []
    conflicts: list[Conflict] = []
    for start, end in pairwise(edges):
        if end <= start:
            continue
        base = window_at(windows, start)
        tuning_name = base.tuning_name
        tuning_open = list(base.tuning_open_midi)
        capo = base.capo
        tuning_status = base.tuning_status
        capo_status = base.capo_status
        instruction_ids = list(base.instruction_ids)
        evidence = list(base.evidence)
        active = [
            item
            for item in setup_corrections
            if item.t_start <= start < item.t_end or (start == item.t_start)
        ]
        for correction in sorted(active, key=lambda item: (item.t_start, item.id)):
            if correction.kind == "tuning":
                new_name, new_open = _tuning_from_correction(correction, base)
                if (base.tuning_name, tuple(base.tuning_open_midi)) != (new_name, tuple(new_open)):
                    conflicts.append(
                        Conflict(
                            kind="user_tuning",
                            description=(
                                f"user correction sets tuning to {new_name}; spoken setup was "
                                f"{base.tuning_name}"
                            ),
                            t=correction.t_start,
                            evidence=[
                                EvidenceRef(
                                    source="user_corrected",
                                    kind="correction",
                                    ref=correction.id,
                                    t=correction.t_start,
                                    quote=correction.note,
                                ),
                                EvidenceRef(
                                    source="transcript_explicit",
                                    kind="setup_window",
                                    ref=f"{base.start:.3f}",
                                    t=base.start,
                                    quote="; ".join(base.evidence) or None,
                                ),
                            ],
                        )
                    )
                tuning_name, tuning_open = new_name, new_open
                tuning_status = "stated"
                evidence.append(correction.note or f"user tuning correction {correction.id}")
            elif correction.kind == "capo" and correction.capo_fret is not None:
                if base.capo != correction.capo_fret:
                    conflicts.append(
                        Conflict(
                            kind="user_capo",
                            description=(
                                f"user correction sets capo {correction.capo_fret}; spoken setup "
                                f"was capo {base.capo}"
                            ),
                            t=correction.t_start,
                            evidence=[
                                EvidenceRef(
                                    source="user_corrected",
                                    kind="correction",
                                    ref=correction.id,
                                    t=correction.t_start,
                                    quote=correction.note,
                                ),
                                EvidenceRef(
                                    source="transcript_explicit",
                                    kind="setup_window",
                                    ref=f"{base.start:.3f}",
                                    t=base.start,
                                    quote="; ".join(base.evidence) or None,
                                ),
                            ],
                        )
                    )
                capo = correction.capo_fret
                capo_status = "stated"
                evidence.append(correction.note or f"user capo correction {correction.id}")
        out.append(
            SetupWindow(
                start=start,
                end=end,
                tuning_name=tuning_name,
                tuning_open_midi=tuning_open,
                capo=capo,
                tuning_status=tuning_status,
                capo_status=capo_status,
                instruction_ids=instruction_ids,
                evidence=evidence,
            )
        )
    return out or windows, conflicts


def correction_tuning(window: SetupWindow) -> Tuning:
    return Tuning(window.tuning_name, tuple(window.tuning_open_midi))
