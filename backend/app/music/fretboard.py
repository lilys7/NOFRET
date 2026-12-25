"""capo handling and note-to-fret mapping.

the capo offset is applied in `sounding_pitch` only. every other function goes through it,
so the offset can never be added twice.
"""

from dataclasses import dataclass

from app.music.tuning import STRING_COUNT, Tuning

DEFAULT_MAX_FRET = 22
MAX_CAPO_FRET = 12


class InvalidPositionError(ValueError):
    pass


@dataclass(frozen=True, order=True)
class FretPosition:
    """a fretted note. `fret` is relative to the capo (0 = open string at the capo)."""

    string: int
    fret: int

    def absolute_fret(self, capo: int) -> int:
        return self.fret + capo


def validate_capo(capo: int) -> None:
    if not 0 <= capo <= MAX_CAPO_FRET:
        raise InvalidPositionError(f"capo must be 0..{MAX_CAPO_FRET}, got {capo}")


def sounding_pitch(
    tuning: Tuning, position: FretPosition, capo: int = 0, max_fret: int = DEFAULT_MAX_FRET
) -> int:
    validate_capo(capo)
    if not 1 <= position.string <= STRING_COUNT:
        raise InvalidPositionError(f"string must be 1..{STRING_COUNT}, got {position.string}")
    if position.fret < 0 or position.absolute_fret(capo) > max_fret:
        raise InvalidPositionError(
            f"fret {position.fret} with capo {capo} is outside 0..{max_fret - capo}"
        )
    return tuning.open_pitch(position.string) + capo + position.fret


def positions_for_pitch(
    pitch_midi: int, tuning: Tuning, capo: int = 0, max_fret: int = DEFAULT_MAX_FRET
) -> list[FretPosition]:
    """all playable (string, relative fret) positions for a sounding pitch."""
    validate_capo(capo)
    result: list[FretPosition] = []
    for string in range(1, STRING_COUNT + 1):
        fret = pitch_midi - tuning.open_pitch(string) - capo
        if 0 <= fret <= max_fret - capo:
            result.append(FretPosition(string, fret))
    return result


def playable_range(
    tuning: Tuning, capo: int = 0, max_fret: int = DEFAULT_MAX_FRET
) -> tuple[int, int]:
    lowest = min(tuning.open_midi) + capo
    highest = max(tuning.open_midi) + max_fret
    return lowest, highest
