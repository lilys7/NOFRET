"""chord symbols, voicing validation and pitch-class chord identification."""

import re
from dataclasses import dataclass, field

from app.music.fretboard import (
    DEFAULT_MAX_FRET,
    FretPosition,
    InvalidPositionError,
    sounding_pitch,
)
from app.music.pitch import parse_note, pc_name
from app.music.tuning import STRING_COUNT, Tuning

# intervals in semitones above the root
QUALITIES: dict[str, tuple[int, ...]] = {
    "": (0, 4, 7),
    "m": (0, 3, 7),
    "5": (0, 7),
    "dim": (0, 3, 6),
    "aug": (0, 4, 8),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
    "6": (0, 4, 7, 9),
    "m6": (0, 3, 7, 9),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10),
    "m7b5": (0, 3, 6, 10),
    "dim7": (0, 3, 6, 9),
    "7sus4": (0, 5, 7, 10),
    "add9": (0, 2, 4, 7),
    "madd9": (0, 2, 3, 7),
    "9": (0, 2, 4, 7, 10),
    "maj9": (0, 2, 4, 7, 11),
    "m9": (0, 2, 3, 7, 10),
}
# tones that may be omitted from a voicing without changing the chord identity
_OPTIONAL_INTERVALS = {7}

_QUALITY_ALIASES = {
    "maj": "",
    "major": "",
    "M": "",
    "min": "m",
    "minor": "m",
    "-": "m",
    "sus": "sus4",
    "M7": "maj7",
    "Δ": "maj7",
    "Δ7": "maj7",
    "min7": "m7",
    "-7": "m7",
    "ø": "m7b5",
    "°": "dim",
    "o": "dim",
    "+": "aug",
    "add2": "add9",
}

_SYMBOL_RE = re.compile(r"^([A-G][#b]?)([^/]*)(?:/([A-G][#b]?))?$")
# fingers available for fretted notes (thumb-over is not modelled)
FRETTING_FINGERS = 4


class InvalidChordError(ValueError):
    pass


@dataclass(frozen=True)
class Chord:
    root_pc: int
    quality: str
    bass_pc: int | None = None

    @property
    def pitch_classes(self) -> frozenset[int]:
        pcs = {(self.root_pc + i) % 12 for i in QUALITIES[self.quality]}
        if self.bass_pc is not None:
            pcs.add(self.bass_pc)
        return frozenset(pcs)

    @property
    def required_pitch_classes(self) -> frozenset[int]:
        return frozenset(
            (self.root_pc + i) % 12 for i in QUALITIES[self.quality] if i not in _OPTIONAL_INTERVALS
        )

    def transpose(self, semitones: int) -> "Chord":
        bass = None if self.bass_pc is None else (self.bass_pc + semitones) % 12
        return Chord((self.root_pc + semitones) % 12, self.quality, bass)

    @property
    def symbol(self) -> str:
        bass = f"/{pc_name(self.bass_pc)}" if self.bass_pc is not None else ""
        return f"{pc_name(self.root_pc)}{self.quality}{bass}"


def parse_chord(symbol: str) -> Chord:
    match = _SYMBOL_RE.match(symbol.strip().replace(" ", ""))
    if not match:
        raise InvalidChordError(f"not a chord symbol: {symbol!r}")
    root, quality, bass = match.groups()
    quality = _QUALITY_ALIASES.get(quality, quality)
    if quality not in QUALITIES:
        raise InvalidChordError(f"unsupported chord quality {quality!r} in {symbol!r}")
    return Chord(
        root_pc=parse_note(root)[0],
        quality=quality,
        bass_pc=parse_note(bass)[0] if bass else None,
    )


@dataclass(frozen=True)
class Voicing:
    """fret per string number; None = muted/not played. frets are relative to the capo."""

    frets: dict[int, int | None]

    def positions(self) -> list[FretPosition]:
        return [FretPosition(s, f) for s, f in sorted(self.frets.items()) if f is not None]


@dataclass
class VoicingCheck:
    playable: bool
    matches_chord: bool
    sounding_pcs: frozenset[int]
    missing_pcs: frozenset[int]
    extra_pcs: frozenset[int]
    fret_span: int
    fingers_needed: int
    uses_barre: bool
    problems: list[str] = field(default_factory=list)


def fingers_needed(positions: list[FretPosition]) -> tuple[int, bool]:
    """estimate fretting fingers; one finger can barre the lowest fretted fret."""
    fretted = [p for p in positions if p.fret > 0]
    if not fretted:
        return 0, False
    lowest = min(p.fret for p in fretted)
    at_lowest = [p for p in fretted if p.fret == lowest]
    if len(at_lowest) >= 2:
        # a barre at the lowest fret covers every string between its outer notes
        others = [p for p in fretted if p.fret != lowest]
        return 1 + len(others), True
    return len(fretted), False


def check_voicing(
    voicing: Voicing,
    tuning: Tuning,
    capo: int = 0,
    chord: Chord | None = None,
    *,
    max_span: int = 4,
    max_fret: int = DEFAULT_MAX_FRET,
) -> VoicingCheck:
    problems: list[str] = []
    positions = voicing.positions()
    pitches: list[int] = []
    for s in voicing.frets:
        if not 1 <= s <= STRING_COUNT:
            problems.append(f"invalid string {s}")
    for p in positions:
        try:
            pitches.append(sounding_pitch(tuning, p, capo, max_fret))
        except InvalidPositionError as exc:
            problems.append(str(exc))
    fretted = [p.fret for p in positions if p.fret > 0]
    span = (max(fretted) - min(fretted) + 1) if fretted else 0
    if span > max_span:
        problems.append(f"fret span {span} exceeds {max_span}")
    n_fingers, barre = fingers_needed(positions)
    if n_fingers > FRETTING_FINGERS:
        problems.append(f"needs {n_fingers} fretting fingers")
    sounding = frozenset(p % 12 for p in pitches)
    missing: frozenset[int] = frozenset()
    extra: frozenset[int] = frozenset()
    matches = True
    if chord is not None:
        missing = chord.required_pitch_classes - sounding
        extra = sounding - chord.pitch_classes
        matches = not missing and not extra
        if chord.bass_pc is not None and pitches:
            matches = matches and min(pitches) % 12 == chord.bass_pc
    return VoicingCheck(
        playable=not problems,
        matches_chord=matches,
        sounding_pcs=sounding,
        missing_pcs=missing,
        extra_pcs=extra,
        fret_span=span,
        fingers_needed=n_fingers,
        uses_barre=barre,
        problems=problems,
    )


def identify_chords(pcs: set[int] | frozenset[int], bass_pc: int | None = None) -> list[Chord]:
    """chords whose tones exactly explain the pitch classes, best (smallest, root in bass) first."""
    pcs = frozenset(pcs)
    if not pcs:
        return []
    found: list[tuple[int, int, str, Chord]] = []
    for root in range(12):
        for quality, intervals in QUALITIES.items():
            chord = Chord(root, quality)
            if not chord.required_pitch_classes <= pcs or not pcs <= chord.pitch_classes:
                continue
            bass_penalty = 0 if bass_pc is None or bass_pc == root else 1
            found.append((bass_penalty, len(intervals), quality, chord))
    found.sort(key=lambda t: (t[0], t[1], t[2], t[3].root_pc))
    return [c for *_, c in found]
