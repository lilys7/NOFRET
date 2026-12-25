"""guitar tunings as open-string midi pitches."""

import re
from dataclasses import dataclass

from app.music.pitch import midi_to_name, parse_note, pitch_class

STRING_COUNT = 6
# standard tuning midi pitches by string number 1..6: e4 b3 g3 d3 a2 e2
_STANDARD = (64, 59, 55, 50, 45, 40)


class InvalidTuningError(ValueError):
    pass


@dataclass(frozen=True)
class Tuning:
    """open pitches indexed by string number: open_midi[0] is string 1 (highest)."""

    name: str
    open_midi: tuple[int, ...]

    def __post_init__(self) -> None:
        if len(self.open_midi) != STRING_COUNT:
            raise InvalidTuningError(f"expected {STRING_COUNT} strings, got {len(self.open_midi)}")

    def open_pitch(self, string: int) -> int:
        if not 1 <= string <= STRING_COUNT:
            raise InvalidTuningError(f"string must be 1..{STRING_COUNT}, got {string}")
        return self.open_midi[string - 1]

    def low_to_high_names(self) -> list[str]:
        return [midi_to_name(m) for m in reversed(self.open_midi)]

    @classmethod
    def from_low_to_high(cls, name: str, midi_low_to_high: list[int]) -> "Tuning":
        return cls(name, tuple(reversed(midi_low_to_high)))

    @classmethod
    def from_note_names(cls, notes_low_to_high: list[str], name: str | None = None) -> "Tuning":
        """build a tuning from names ordered string 6 -> string 1, as instructors say them.

        names without octaves get the octave closest to the standard pitch of that string;
        ties resolve downward because alternate tunings usually lower strings.
        """
        if len(notes_low_to_high) != STRING_COUNT:
            raise InvalidTuningError(f"expected {STRING_COUNT} notes, got {notes_low_to_high}")
        standard_low_to_high = list(reversed(_STANDARD))
        midi: list[int] = []
        for note, reference in zip(notes_low_to_high, standard_low_to_high, strict=True):
            pc, octave = parse_note(note)
            if octave is not None:
                midi.append((octave + 1) * 12 + pc)
                continue
            base = reference - ((reference - pc) % 12)  # nearest at or below reference
            midi.append(base if reference - base <= 6 else base + 12)
        return cls.from_low_to_high(name or "".join(notes_low_to_high), midi)


STANDARD = Tuning("standard", _STANDARD)
PRESETS: dict[str, Tuning] = {
    "standard": STANDARD,
    "drop_d": Tuning.from_note_names(["D", "A", "D", "G", "B", "E"], "drop_d"),
    "dadgad": Tuning.from_note_names(["D", "A", "D", "G", "A", "D"], "dadgad"),
    "open_d": Tuning.from_note_names(["D", "A", "D", "F#", "A", "D"], "open_d"),
    "open_g": Tuning.from_note_names(["D", "G", "D", "G", "B", "D"], "open_g"),
    "half_step_down": Tuning("half_step_down", tuple(m - 1 for m in _STANDARD)),
    "whole_step_down": Tuning("whole_step_down", tuple(m - 2 for m in _STANDARD)),
}

_ALIASES = {
    "standard": "standard",
    "e standard": "standard",
    "eadgbe": "standard",
    "drop d": "drop_d",
    "dropd": "drop_d",
    "dadgbe": "drop_d",
    "dadgad": "dadgad",
    "open d": "open_d",
    "dadf#ad": "open_d",
    "open g": "open_g",
    "dgdgbd": "open_g",
    "half step down": "half_step_down",
    "half-step down": "half_step_down",
    "eb standard": "half_step_down",
    "e flat standard": "half_step_down",
    "eflat standard": "half_step_down",
    "whole step down": "whole_step_down",
    "whole-step down": "whole_step_down",
    "d standard": "whole_step_down",
}

_LETTER_RUN = re.compile(r"[A-G][#b♯♭]?")


def resolve_tuning(text: str) -> Tuning | None:
    """map a spoken/written tuning ('drop d', 'DADGAD', 'D A D G A D') to a tuning."""
    key = re.sub(r"\s+", " ", text.strip().lower()).removesuffix(" tuning").strip()
    if key in _ALIASES:
        return PRESETS[_ALIASES[key]]
    compact = re.sub(r"[\s,\-]", "", text.strip())
    if compact.islower():
        # in all-lowercase text 'b' is the note b, never a flat ('eadgbe')
        compact = compact.upper()
    letters = _LETTER_RUN.findall(compact)
    if len(letters) == STRING_COUNT and "".join(letters) == compact:
        tuning = Tuning.from_note_names(letters)
        for preset in PRESETS.values():
            if preset.open_midi == tuning.open_midi:
                return preset
        return tuning
    return None


def strings_with_pitch_class(tuning: Tuning, letter: str) -> list[int]:
    pc = pitch_class(letter)
    return [s for s in range(1, STRING_COUNT + 1) if tuning.open_pitch(s) % 12 == pc]
