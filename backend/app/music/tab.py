"""renderer-independent tab notation model and serialization."""

from collections.abc import Sequence
from itertools import pairwise
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from app.music.diagrams import ChordDiagram
from app.music.fingering import AssignedNote
from app.music.patterns import PlayPattern
from app.music.tuning import STRING_COUNT, Tuning

TAB_SCHEMA_VERSION = "0.3.0"
Technique = Literal[
    "hammer_on", "pull_off", "slide", "bend", "mute", "harmonic", "palm_mute", "vibrato"
]


class SetupLike(Protocol):
    start: float
    end: float
    capo: int
    tuning_name: str
    tuning_open_midi: list[int]


class TabSetupWindow(BaseModel):
    start: float
    end: float
    tuning_name: str
    tuning_open_midi: list[int]
    capo: int


class TabNote(BaseModel):
    string: int = Field(ge=1, le=STRING_COUNT)
    fret: int = Field(ge=0, description="relative to the capo")
    start: float
    duration: float
    pitch_midi: int
    techniques: list[Technique] = Field(default_factory=list)
    confidence: float | None = None


class TabBeat(BaseModel):
    index: int
    start: float
    end: float
    notes: list[TabNote] = Field(default_factory=list)


class TabMeasure(BaseModel):
    index: int
    start: float
    end: float
    notes: list[TabNote]
    beats: list[TabBeat] = Field(default_factory=list)
    chord_labels: list[str] = Field(default_factory=list)
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    capo: int | None = None
    tuning_name: str | None = None
    tuning_open_midi: list[int] | None = None


class TabSection(BaseModel):
    name: str
    start: float
    measures: list[TabMeasure]


class TabArrangement(BaseModel):
    schema_version: str = TAB_SCHEMA_VERSION
    tuning_name: str
    tuning_open_midi: list[int] = Field(description="by string number 1..6")
    capo: int
    fret_reference: Literal["relative_to_capo"] = "relative_to_capo"
    time_signature: str = "4/4"
    time_signature_assumed: bool = True
    tempo_bpm: float | None = None
    sections: list[TabSection]
    chord_diagrams: list[ChordDiagram] = Field(default_factory=list)
    patterns: list[PlayPattern] = Field(default_factory=list)
    setup_windows: list[TabSetupWindow] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def measure_boundaries(
    beat_times: list[float],
    end_time: float,
    beats_per_measure: int = 4,
    fallback_seconds: float = 2.0,
) -> list[tuple[float, float]]:
    """measure windows from beat times; fixed windows when beats are unavailable."""
    if len(beat_times) >= beats_per_measure * 2:
        starts = beat_times[::beats_per_measure]
        bounds = list(zip(starts, [*starts[1:], max(end_time, starts[-1])], strict=True))
        if bounds[0][0] > 0:
            bounds.insert(0, (0.0, bounds[0][0]))
        return [(a, b) for a, b in bounds if b > a]
    bounds = []
    t = 0.0
    while t < end_time:
        bounds.append((t, min(t + fallback_seconds, end_time)))
        t += fallback_seconds
    return bounds


def split_bounds_at(
    bounds: list[tuple[float, float]], times: list[float]
) -> list[tuple[float, float]]:
    """split measure windows at setup changes so each measure has one capo and tuning."""
    splits = sorted({t for t in times if t > 0})
    out: list[tuple[float, float]] = []
    for start, end in bounds:
        cuts = [start, *[t for t in splits if start < t < end], end]
        out.extend((a, b) for a, b in pairwise(cuts) if b > a)
    return out


def setup_for_time(windows: list[TabSetupWindow], t: float) -> TabSetupWindow | None:
    for window in windows:
        if window.start <= t < window.end:
            return window
    return windows[-1] if windows else None


def beats_for_measure(
    start: float,
    end: float,
    beat_times: list[float],
    notes: list[TabNote],
) -> list[TabBeat]:
    """split a measure into beats. one beat covering the whole measure if beats are missing."""
    inner = [time for time in beat_times if start < time < end]
    edges = [start, *inner, end]
    beats: list[TabBeat] = []
    for index, (beat_start, beat_end) in enumerate(pairwise(edges)):
        if beat_end <= beat_start:
            continue
        beats.append(
            TabBeat(
                index=index,
                start=round(beat_start, 3),
                end=round(beat_end, 3),
                notes=[note for note in notes if beat_start <= note.start < beat_end],
            )
        )
    return beats or [TabBeat(index=0, start=round(start, 3), end=round(end, 3), notes=notes)]


def _tab_windows(windows: Sequence[SetupLike] | None) -> list[TabSetupWindow]:
    if not windows:
        return []
    return [
        TabSetupWindow(
            start=window.start,
            end=window.end,
            tuning_name=window.tuning_name,
            tuning_open_midi=list(window.tuning_open_midi),
            capo=window.capo,
        )
        for window in windows
    ]


def build_arrangement(
    assigned: list[AssignedNote],
    tuning: Tuning,
    capo: int,
    *,
    beat_times: list[float],
    tempo_bpm: float | None,
    end_time: float,
    sections: list[tuple[str, float]] | None = None,
    chord_labels: list[tuple[float, float, str]] | None = None,
    chord_diagrams: list[ChordDiagram] | None = None,
    patterns: list[PlayPattern] | None = None,
    warnings: list[str] | None = None,
    low_confidence_threshold: float = 0.35,
    setup_windows: Sequence[SetupLike] | None = None,
) -> TabArrangement:
    tab_windows = _tab_windows(setup_windows)
    bounds = measure_boundaries(beat_times, end_time)
    if tab_windows:
        bounds = split_bounds_at(bounds, [window.start for window in tab_windows])
    measures: list[TabMeasure] = []
    notes_sorted = sorted(assigned, key=lambda a: a.note.start)
    i = 0
    for idx, (start, end) in enumerate(bounds):
        notes: list[TabNote] = []
        while i < len(notes_sorted) and notes_sorted[i].note.start < end:
            a = notes_sorted[i]
            notes.append(
                TabNote(
                    string=a.position.string,
                    fret=a.position.fret,
                    start=a.note.start,
                    duration=round(a.note.end - a.note.start, 4),
                    pitch_midi=a.note.pitch_midi,
                    confidence=round(a.note.amplitude, 3),
                )
            )
            i += 1
        reasons = []
        if notes and sum(n.confidence or 0 for n in notes) / len(notes) < low_confidence_threshold:
            reasons.append("low note detection scores")
        labels = sorted({lbl for (cs, ce, lbl) in (chord_labels or []) if cs < end and ce > start})
        active = setup_for_time(tab_windows, start)
        measures.append(
            TabMeasure(
                index=idx,
                start=round(start, 3),
                end=round(end, 3),
                notes=notes,
                beats=beats_for_measure(start, end, beat_times, notes),
                chord_labels=labels,
                needs_review=bool(reasons),
                review_reasons=reasons,
                capo=active.capo if active else None,
                tuning_name=active.tuning_name if active else None,
                tuning_open_midi=list(active.tuning_open_midi) if active else None,
            )
        )

    section_marks = sorted(sections or [], key=lambda s: s[1]) or [("Full", 0.0)]
    if section_marks[0][1] > 0:
        section_marks.insert(0, ("Intro (unlabeled)", 0.0))
    tab_sections: list[TabSection] = []
    for k, (name, s_start) in enumerate(section_marks):
        s_end = section_marks[k + 1][1] if k + 1 < len(section_marks) else float("inf")
        ms = [m for m in measures if s_start <= m.start < s_end]
        if ms:
            tab_sections.append(TabSection(name=name, start=round(s_start, 3), measures=ms))

    return TabArrangement(
        tuning_name=tuning.name,
        tuning_open_midi=list(tuning.open_midi),
        capo=capo,
        tempo_bpm=round(tempo_bpm, 1) if tempo_bpm else None,
        sections=tab_sections,
        chord_diagrams=chord_diagrams or [],
        patterns=patterns or [],
        setup_windows=tab_windows,
        warnings=warnings or [],
    )


def render_ascii(arrangement: TabArrangement, measures_per_line: int = 4, cols: int = 16) -> str:
    """plain-text preview for the cli. the web app uses its own renderer."""
    tuning = Tuning(arrangement.tuning_name, tuple(arrangement.tuning_open_midi))
    labels = [n.rstrip("0123456789-") for n in reversed(tuning.low_to_high_names())]
    capo = f"capo {arrangement.capo} (frets relative to capo)" if arrangement.capo else "no capo"
    out = [f"tuning: {arrangement.tuning_name} ({' '.join(reversed(labels))}), {capo}"]
    if len({(w.tuning_name, w.capo) for w in arrangement.setup_windows}) > 1:
        out.append("setup timeline:")
        for window in arrangement.setup_windows:
            capo_label = f"capo {window.capo}" if window.capo else "no capo"
            out.append(
                f"  {window.start:.1f}s-{window.end:.1f}s  {window.tuning_name}, {capo_label}"
            )
    for section in arrangement.sections:
        out.append(f"\n[{section.name}]")
        ms = section.measures
        for row in range(0, len(ms), measures_per_line):
            chunk = ms[row : row + measures_per_line]
            header = "  "
            lines = [f"{labels[s - 1]:<2}" for s in range(1, STRING_COUNT + 1)]
            for m in chunk:
                width = cols * 2
                cells = [["-"] * width for _ in range(STRING_COUNT)]
                length = max(m.end - m.start, 1e-6)
                for n in m.notes:
                    col = min(int((n.start - m.start) / length * cols) * 2, width - 2)
                    text = str(n.fret)
                    for k, ch in enumerate(text[:2]):
                        cells[n.string - 1][col + k] = ch
                mark = "*" if m.needs_review else " "
                tag = f"{m.index + 1}{mark}{','.join(m.chord_labels)}"
                header += "|" + tag[:width].ljust(width)
                for s in range(STRING_COUNT):
                    lines[s] += "|" + "".join(cells[s])
            out.append(header)
            out.extend(line + "|" for line in lines)
    if arrangement.warnings:
        out.append("\nwarnings:")
        out.extend(f"- {w}" for w in arrangement.warnings)
    return "\n".join(out)
