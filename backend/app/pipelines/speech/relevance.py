"""cheap pre-filter that keeps only transcript segments with musical content.

talk-only segments ("I don't know why I'm saying any of this") are skipped before the llm
runs, which cuts llm time roughly in half on a typical tutorial. the filter is deliberately
recall-first: a missed instruction costs more than an extra segment sent to the llm.

segment ids are never changed, so evidence checks still run against the full transcript.
"""

import re

from app.ai.interfaces import TranscriptSegment
from app.pipelines.speech.rules import SPELLED_TUNING_RE

# instruction vocabulary: capo, tuning, string/fret/finger, technique, picking, sections
_VOCABULARY = re.compile(
    r"\b(capo|tuning|tune|tuned|strings?|frets?|fingers?|thumb|pinch|pick(?:ing)?|strum\w*|"
    r"hammer[- ]?ons?|pull[- ]?offs?|slides?|bends?|barre|shapes?|riff|tempo|bpm|"
    r"intro|introduction|verse|chorus|bridge|outro|solo|pre-?chorus|coda|"
    r"drop d|dadgad|open d|open g|half[- ]step|whole[- ]step)\b",
    re.IGNORECASE,
)
# chord symbols are case-sensitive so ordinary words ("am", "add") do not match
_CHORD = re.compile(r"\b[A-G](?:#|b|sharp|flat)?(?:m|maj7|min|sus[24]|dim|aug|add9|7|9)\b")
_ORDINAL_FRET = re.compile(
    r"\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth"
    r"|\d{1,2})\s+(?:fret|string)s?\b",
    re.IGNORECASE,
)


def is_musical(text: str) -> bool:
    return bool(
        _VOCABULARY.search(text)
        or _CHORD.search(text)
        or _ORDINAL_FRET.search(text)
        or SPELLED_TUNING_RE.search(text)
    )


def select_relevant(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """segments that mention musical content, plus the segment after each hit.

    the following segment is kept because instructions often continue into the next segment
    ("...tune it down a full step" / "to D").
    """
    hits = [i for i, seg in enumerate(segments) if is_musical(seg.text)]
    keep = set(hits) | {i + 1 for i in hits if i + 1 < len(segments)}
    return [segments[i] for i in sorted(keep)]
