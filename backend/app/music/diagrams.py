"""playable chord diagrams for a tuning and capo."""

from itertools import product

from pydantic import BaseModel, Field

from app.music.chords import Chord, Voicing, check_voicing, parse_chord
from app.music.fretboard import DEFAULT_MAX_FRET, FretPosition, sounding_pitch
from app.music.tuning import STRING_COUNT, Tuning

DIAGRAM_MAX_FRET = 12
MAX_POSITION_SPAN = 4
DEFAULT_DIAGRAM_LIMIT = 8


class ChordDiagram(BaseModel):
    symbol: str
    tuning_name: str
    capo: int
    frets: list[int | None] = Field(description="string 6 to string 1; none means muted")
    sounding_midi: list[int | None]
    fingers_needed: int
    uses_barre: bool
    position: int


def _windows(max_fret: int) -> list[int]:
    return list(range(0, max_fret - MAX_POSITION_SPAN + 2))


def _string_choices(start: int, max_fret: int) -> list[int | None]:
    choices: list[int | None] = [None]
    if start == 0:
        choices.append(0)
        choices.extend(range(1, MAX_POSITION_SPAN + 1))
        return choices
    stop = min(start + MAX_POSITION_SPAN - 1, max_fret)
    choices.extend(range(start, stop + 1))
    return choices


def _bass_pc(diagram: ChordDiagram) -> int | None:
    for pitch in diagram.sounding_midi:
        if pitch is not None:
            return pitch % 12
    return None


def _rank(
    diagram: ChordDiagram, root_pc: int, muted: int, open_strings: int
) -> tuple[int, int, int, int, int, str]:
    bass_penalty = 0 if _bass_pc(diagram) == root_pc else 1
    return (
        bass_penalty,
        diagram.position,
        muted,
        -open_strings,
        diagram.fingers_needed,
        diagram.symbol,
    )


def diagram_from_voicing(
    voicing: Voicing,
    chord: Chord,
    tuning: Tuning,
    capo: int = 0,
    *,
    max_fret: int = DEFAULT_MAX_FRET,
) -> ChordDiagram | None:
    check = check_voicing(voicing, tuning, capo, chord, max_fret=max_fret)
    if not check.playable or not check.matches_chord:
        return None
    frets = [voicing.frets.get(string) for string in range(STRING_COUNT, 0, -1)]
    sounding: list[int | None] = []
    for string, fret in zip(range(STRING_COUNT, 0, -1), frets, strict=True):
        if fret is None:
            sounding.append(None)
            continue
        sounding.append(sounding_pitch(tuning, FretPosition(string, fret), capo, max_fret))
    fretted = [fret for fret in frets if fret]
    return ChordDiagram(
        symbol=chord.symbol,
        tuning_name=tuning.name,
        capo=capo,
        frets=frets,
        sounding_midi=sounding,
        fingers_needed=check.fingers_needed,
        uses_barre=check.uses_barre,
        position=min(fretted) if fretted else 0,
    )


def suggest_voicings(
    chord: Chord | str,
    tuning: Tuning,
    capo: int = 0,
    *,
    max_fret: int = DIAGRAM_MAX_FRET,
    limit: int = DEFAULT_DIAGRAM_LIMIT,
) -> list[ChordDiagram]:
    parsed = parse_chord(chord) if isinstance(chord, str) else chord
    found: dict[tuple[int | None, ...], ChordDiagram] = {}
    for start in _windows(max_fret):
        choices = _string_choices(start, max_fret)
        for combo in product(choices, repeat=STRING_COUNT):
            if all(fret is None for fret in combo):
                continue
            voicing = Voicing({string: combo[STRING_COUNT - string] for string in range(1, 7)})
            diagram = diagram_from_voicing(voicing, parsed, tuning, capo, max_fret=max_fret)
            if diagram is None:
                continue
            key = tuple(diagram.frets)
            found.setdefault(key, diagram)
    ranked = sorted(
        found.values(),
        key=lambda item: _rank(
            item,
            parsed.root_pc,
            muted=sum(1 for fret in item.frets if fret is None),
            open_strings=sum(1 for fret in item.frets if fret == 0),
        ),
    )
    return ranked[:limit]
