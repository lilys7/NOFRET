"""deterministic guitar music engine. no i/o, no model calls.

string numbering: 1 = highest-pitched string, 6 = lowest-pitched string.
fret numbers in tabs are relative to the capo unless stated otherwise.
"""

from app.music.chords import check_voicing, identify_chords, parse_chord
from app.music.diagrams import ChordDiagram, suggest_voicings
from app.music.fingering import optimize_fingering
from app.music.fretboard import positions_for_pitch, sounding_pitch
from app.music.patterns import PlayPattern, parse_pattern
from app.music.serialize import dump_arrangement, load_arrangement
from app.music.tab import TabArrangement, build_arrangement, render_ascii
from app.music.tuning import PRESETS, STANDARD, resolve_tuning

__all__ = [
    "PRESETS",
    "STANDARD",
    "ChordDiagram",
    "PlayPattern",
    "TabArrangement",
    "build_arrangement",
    "check_voicing",
    "dump_arrangement",
    "identify_chords",
    "load_arrangement",
    "optimize_fingering",
    "parse_chord",
    "parse_pattern",
    "positions_for_pitch",
    "render_ascii",
    "resolve_tuning",
    "sounding_pitch",
    "suggest_voicings",
]
