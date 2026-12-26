"""rule-based extraction of tuning and capo statements.

runs without any model, and gives independent evidence that can be checked against the llm.
"""

import re

from app.ai.interfaces import Transcript, TranscriptSegment
from app.music.tuning import Tuning, resolve_tuning
from app.pipelines.ir import Instruction
from app.pipelines.speech.normalize import ordinal_to_int

_NUM = (
    r"(\d{1,2}|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth"
    r"|1st|2nd|3rd|[4-9]th|1[0-2]th|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
)
_CAPO_PATTERNS = [
    re.compile(rf"\bcapo\b[^.?!]{{0,30}}?\b{_NUM}\s+fret", re.I),
    re.compile(rf"\bcapo\s+(?:on|at)\s+(?:the\s+)?{_NUM}\b", re.I),
    re.compile(rf"\bcapo\s+{_NUM}\b", re.I),
]
_NO_CAPO = re.compile(
    r"\b("
    r"no capo|"
    r"without (?:a |the )?capo|"
    r"don'?t need (?:a |the )?capo|"
    r"take (?:the |your )?capo off|"
    r"remove (?:the |your )?capo|"
    r"capo off"
    r")\b",
    re.I,
)
_TUNING = re.compile(
    r"\b(drop d|dadgad|open d|open g|half[- ]step down|whole[- ]step down|e ?flat standard"
    r"|eb standard|d standard|standard tuning)\b",
    re.I,
)

# six spoken note names in a row, e.g. "D, A, D, F sharp, A, D" (uppercase letters only, so the
# article "a" is never read as a note). assumed to run from the 6th string to the 1st.
_NOTE = r"[A-G](?:\s?(?:sharp|flat)|#|b)?"
SPELLED_TUNING_RE = re.compile(rf"\b{_NOTE}(?:(?:\s*,\s*|\s+)(?:and\s+)?{_NOTE}){{5}}\b")


def _spelled_tuning(text: str) -> tuple[str, Tuning] | None:
    m = SPELLED_TUNING_RE.search(text)
    if not m:
        return None
    names = [
        n.replace(" ", "").replace("sharp", "#").replace("flat", "b")
        for n in re.findall(_NOTE, m.group(0))
    ]
    if len(names) != 6:
        return None
    tuning = resolve_tuning("".join(names))
    return (m.group(0), tuning) if tuning else None


def extract_rule_based(transcript: Transcript) -> list[Instruction]:
    found: list[Instruction] = []
    for seg in transcript.segments:
        text = seg.text
        no_capo = _NO_CAPO.search(text)
        if no_capo:
            found.append(_make(seg, "capo", no_capo.group(0), capo_fret=0, n=len(found)))
        else:
            for pattern in _CAPO_PATTERNS:
                m = pattern.search(text)
                if m:
                    fret = ordinal_to_int(m.group(1).lower())
                    if fret is not None and 1 <= fret <= 12:
                        found.append(_make(seg, "capo", m.group(0), capo_fret=fret, n=len(found)))
                    break
        spelled = _spelled_tuning(text)
        if spelled:
            evidence, spelled_tuning = spelled
            found.append(
                _make(
                    seg,
                    "tuning",
                    evidence,
                    tuning_name=spelled_tuning.name,
                    tuning_open_midi=list(spelled_tuning.open_midi),
                    n=len(found),
                )
            )
        for m in _TUNING.finditer(text):
            tuning = resolve_tuning(m.group(1))
            if tuning is None:
                continue
            found.append(
                _make(
                    seg,
                    "tuning",
                    m.group(0),
                    tuning_name=tuning.name,
                    tuning_open_midi=list(tuning.open_midi),
                    n=len(found),
                )
            )
    return found


def _make(
    seg: TranscriptSegment, kind: str, evidence: str, *, n: int, **values: object
) -> Instruction:
    return Instruction.model_validate(
        {
            "id": f"rule-{n}",
            "type": kind,
            "source": "transcript_explicit",
            "method": "rule",
            "segment_id": seg.id,
            "t_start": seg.start,
            "t_end": seg.end,
            "evidence": evidence,
            **values,
        }
    )
