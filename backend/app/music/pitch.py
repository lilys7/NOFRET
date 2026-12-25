"""note names, pitch classes and midi numbers."""

import re

SHARP_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_LETTER_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_NOTE_RE = re.compile(r"^([A-Ga-g])([#b♯♭]*)(-?\d+)?$")


class InvalidNoteError(ValueError):
    pass


def parse_note(name: str) -> tuple[int, int | None]:
    """parse 'Eb', 'F#3', 'c4' into (pitch_class, octave or None)."""
    match = _NOTE_RE.match(name.strip())
    if not match:
        raise InvalidNoteError(f"not a note name: {name!r}")
    letter, accidentals, octave = match.groups()
    pc = _LETTER_PC[letter.upper()]
    pc += accidentals.count("#") + accidentals.count("♯")
    pc -= accidentals.count("b") + accidentals.count("♭")
    return pc % 12, int(octave) if octave is not None else None


def pitch_class(name: str) -> int:
    return parse_note(name)[0]


def note_to_midi(name: str) -> int:
    """'E2' -> 40. octave is required. accidentals that cross octaves (cb4, b#3) follow
    the spelled octave of the letter."""
    match = _NOTE_RE.match(name.strip())
    if not match or match.group(3) is None:
        raise InvalidNoteError(f"note needs an octave: {name!r}")
    letter, accidentals, octave = match.groups()
    offset = accidentals.count("#") + accidentals.count("♯")
    offset -= accidentals.count("b") + accidentals.count("♭")
    return (int(octave) + 1) * 12 + _LETTER_PC[letter.upper()] + offset


def midi_to_name(midi: int) -> str:
    return f"{SHARP_NAMES[midi % 12]}{midi // 12 - 1}"


def pc_name(pc: int) -> str:
    return SHARP_NAMES[pc % 12]
