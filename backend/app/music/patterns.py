"""strumming and picking patterns as notation, not audio detections."""

import re
from typing import Literal

from pydantic import BaseModel, Field

StrokeKind = Literal[
    "down",
    "up",
    "mute",
    "bass",
    "thumb",
    "index",
    "middle",
    "ring",
    "rest",
]
PatternKind = Literal["strum", "pick"]

_TOKEN_RE = re.compile(r"[A-Za-z]+|[xX.]")
_ALIASES: dict[str, StrokeKind] = {
    "d": "down",
    "down": "down",
    "u": "up",
    "up": "up",
    "x": "mute",
    "mute": "mute",
    "chuk": "mute",
    "b": "bass",
    "bass": "bass",
    "p": "thumb",
    "thumb": "thumb",
    "i": "index",
    "index": "index",
    "m": "middle",
    "middle": "middle",
    "a": "ring",
    "ring": "ring",
    ".": "rest",
    "rest": "rest",
}
_PICK_KINDS = {"thumb", "index", "middle", "ring", "bass"}


class PatternStroke(BaseModel):
    kind: StrokeKind
    raw: str


class PlayPattern(BaseModel):
    kind: PatternKind
    text: str
    strokes: list[PatternStroke] = Field(default_factory=list)


def parse_pattern(text: str, kind: PatternKind | None = None) -> PlayPattern:
    tokens = _TOKEN_RE.findall(text)
    strokes: list[PatternStroke] = []
    for token in tokens:
        mapped = _ALIASES.get(token.lower())
        if mapped is None:
            continue
        strokes.append(PatternStroke(kind=mapped, raw=token))
    inferred: PatternKind = kind or (
        "pick" if any(stroke.kind in _PICK_KINDS for stroke in strokes) else "strum"
    )
    return PlayPattern(kind=inferred, text=text.strip(), strokes=strokes)
