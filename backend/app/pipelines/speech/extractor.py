"""llm-based instruction extraction with evidence verification.

every llm instruction must quote text that actually appears in the cited segment. anything
that cannot be traced back to the transcript is rejected, so the model cannot add instructions
that were never said.
"""

import re
from dataclasses import dataclass, field

from app.ai.errors import ProviderError, ProviderUnavailableError
from app.ai.interfaces import JsonLLM, Transcript, TranscriptSegment
from app.ai.structured import generate_structured
from app.music.chords import InvalidChordError, parse_chord
from app.music.pitch import InvalidNoteError
from app.music.tuning import STANDARD, InvalidTuningError, Tuning, resolve_tuning
from app.pipelines.ir import Instruction
from app.pipelines.speech.normalize import ORDINALS, normalize_string_reference
from app.pipelines.speech.relevance import select_relevant
from app.pipelines.speech.schemas import (
    ALLOWED_VALUES,
    ExtractedInstruction,
    ExtractionResult,
    generation_schema,
)

SYSTEM_PROMPT = """you extract guitar-teaching instructions from a timestamped tutorial transcript.

rules:
- report only what the instructor actually says. never guess or add musical knowledge.
- every instruction must cite the segment_id it comes from and quote the exact words as evidence.
  keep the quote short: only the words that support the instruction.
- explicit=true only when the instructor directly states it; otherwise explicit=false.
- copy string references verbatim into string_ref (for example "high E", "third string").
  do not convert them to numbers.
- tuning_notes go from the lowest (6th) string to the highest (1st) string, exactly six names.
- capo_fret only when a capo is mentioned. never infer a capo.
- if the instructor says there is no capo, or to take the capo off, capo_fret is 0.
- write only the keys that belong to the instruction type. omit every other key. never write
  null, and never write the word "null".
- required keys for every item: type, segment_id, evidence, explicit, plus:
  tuning -> tuning_name (and tuning_notes if the notes are spelled out);
  capo -> capo_fret; chord -> chord; chord_progression -> chords;
  finger_placement -> string_ref and fret (finger and chord only if said);
  technique -> technique (string_ref, fret, finger only if said);
  section -> section; picking_pattern/strumming_pattern -> pattern; tempo -> tempo_bpm.
- return at most 12 instructions for this transcript chunk.
- if there are no instructions, return {"instructions": []}.

example segment: [4] (20.0s-23.0s) Put your index finger on the fifth fret of the high E string.
example output item: {"type": "finger_placement", "segment_id": 4,
  "evidence": "index finger on the fifth fret of the high E string", "explicit": true,
  "string_ref": "high E string", "fret": 5, "finger": "index"}
"""


@dataclass
class ExtractionOutcome:
    instructions: list[Instruction] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)
    failed_chunks: list[str] = field(default_factory=list)
    segments_total: int = 0
    segments_sent: int = 0


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w#\s]", " ", text.lower())).strip()


def chunk_segments(
    segments: list[TranscriptSegment], max_chars: int
) -> list[list[TranscriptSegment]]:
    chunks: list[list[TranscriptSegment]] = []
    current: list[TranscriptSegment] = []
    size = 0
    for seg in segments:
        line = len(seg.text) + 24
        if current and size + line > max_chars:
            chunks.append(current)
            current, size = [], 0
        current.append(seg)
        size += line
    if current:
        chunks.append(current)
    return chunks


def _format_chunk(chunk: list[TranscriptSegment]) -> str:
    lines = [f"[{s.id}] ({s.start:.1f}s-{s.end:.1f}s) {s.text}" for s in chunk]
    return "transcript segments:\n" + "\n".join(lines)


def _evidence_supported(item: ExtractedInstruction, by_id: dict[int, TranscriptSegment]) -> bool:
    if item.segment_id not in by_id:
        return False
    # allow a quote to run into the neighbouring segments
    window = " ".join(
        by_id[i].text
        for i in (item.segment_id - 1, item.segment_id, item.segment_id + 1)
        if i in by_id
    )
    evidence = _norm(item.evidence)
    return bool(evidence) and evidence in _norm(window)


SECTION_WORDS = (
    "intro",
    "verse",
    "pre-chorus",
    "pre chorus",
    "chorus",
    "bridge",
    "outro",
    "solo",
    "interlude",
    "riff",
    "ending",
    "hook",
    "instrumental",
    "breakdown",
    "coda",
    "turnaround",
)


def _number_mentioned(n: int, text: str) -> bool:
    words = set(re.findall(r"[a-z]+|\d+", text.lower()))
    return str(n) in words or any(w in words for w, v in ORDINALS.items() if v == n)


def _check_type_specific(item: ExtractedInstruction) -> str | None:
    """returns a rejection reason, or None if the instruction is internally consistent."""
    ev = item.evidence.lower()
    if item.type == "section" and not (
        item.section
        and len(item.section) <= 40
        and any(w in item.section.lower() and w in ev for w in SECTION_WORDS)
    ):
        return "section is not a song section named in the evidence"
    if (
        item.type in ("finger_placement", "technique")
        and item.fret is not None
        and not _number_mentioned(item.fret, ev)
    ):
        return f"fret {item.fret} is not mentioned in the evidence"
    if item.type == "capo":
        if item.capo_fret is None:
            return "capo instruction without capo_fret"
        if "capo" not in ev:
            return "capo instruction whose evidence does not mention a capo"
    if item.type == "tuning" and not (item.tuning_name or item.tuning_notes):
        return "tuning instruction without a tuning"
    if item.type == "chord" and not item.chord:
        return "chord instruction without a chord"
    if item.type == "finger_placement" and item.string_ref is None and item.fret is None:
        return "finger placement without string or fret"
    return None


def _resolve_tuning(item: ExtractedInstruction) -> Tuning | None:
    try:
        if item.tuning_notes and len(item.tuning_notes) == 6:
            return Tuning.from_note_names(item.tuning_notes)
        if item.tuning_name:
            return resolve_tuning(item.tuning_name)
    except (InvalidNoteError, InvalidTuningError):
        return None
    return None


def restrict_fields(item: ExtractedInstruction) -> ExtractedInstruction:
    """clear value fields that do not belong to the instruction's type."""
    allowed = set(ALLOWED_VALUES[item.type])
    every = set().union(*ALLOWED_VALUES.values())
    return item.model_copy(update={f: None for f in every - allowed})


def _counted_from_edge(text: str) -> list[int] | None:
    """'third string from the top' depends on whether 'top' means the physically top (low)
    string or the highest-pitched one, so both readings are kept and marked ambiguous."""
    m = re.search(r"(\w+) string from the (top|bottom)", text.lower())
    if not m:
        return None
    n = ORDINALS.get(m.group(1))
    if n is None or not 1 <= n <= 6:
        return None
    physical_top = 7 - n
    return [physical_top, n] if m.group(2) == "top" else [n, physical_top]


def to_instruction(
    item: ExtractedInstruction, seg: TranscriptSegment, idx: int, model: str, tuning: Tuning
) -> Instruction:
    item = restrict_fields(item)
    inst = Instruction(
        id=f"llm-{idx}",
        type=item.type,
        source="transcript_explicit" if item.explicit else "transcript_inferred",
        method="llm",
        extractor_model=model,
        segment_id=seg.id,
        t_start=seg.start,
        t_end=seg.end,
        evidence=item.evidence,
        chord=item.chord,
        chords=item.chords or [],
        capo_fret=item.capo_fret,
        string_ref=item.string_ref,
        fret=item.fret,
        finger=item.finger,
        technique=item.technique,
        section=item.section,
        pattern=item.pattern,
        tempo_bpm=item.tempo_bpm,
    )
    if item.chord:
        try:
            inst.chord = parse_chord(item.chord).symbol
            inst.chord_valid = True
        except InvalidChordError:
            inst.chord_valid = False
    if item.type == "tuning":
        resolved = _resolve_tuning(item)
        if resolved:
            inst.tuning_name = resolved.name
            inst.tuning_open_midi = list(resolved.open_midi)
        else:
            inst.tuning_name = item.tuning_name or " ".join(item.tuning_notes or [])
    if item.string_ref:
        ref = normalize_string_reference(item.string_ref, tuning)
        inst.string_numbers = list(ref.numbers)
        inst.string_ambiguous = ref.ambiguous
        counted = _counted_from_edge(f"{item.string_ref} {item.evidence}")
        if counted:
            inst.string_numbers, inst.string_ambiguous = counted, True
    return inst


def extract_with_llm(
    transcript: Transcript,
    llm: JsonLLM,
    *,
    tuning_hint: Tuning = STANDARD,
    max_chars: int = 4000,
    max_retries: int = 2,
    prefilter: bool = True,
) -> ExtractionOutcome:
    """tuning_hint is used only to resolve letter-named strings ('g string').

    with prefilter=True only musically relevant segments are sent to the llm. evidence is still
    checked against the full transcript, so the grounding rules are unchanged.
    """
    outcome = ExtractionOutcome(segments_total=len(transcript.segments))
    by_id = {s.id: s for s in transcript.segments}
    idx = 0
    source = select_relevant(transcript.segments) if prefilter else transcript.segments
    outcome.segments_sent = len(source)
    wire_schema = generation_schema()
    for chunk in chunk_segments(source, max_chars):
        try:
            result = generate_structured(
                llm,
                system=SYSTEM_PROMPT,
                prompt=_format_chunk(chunk),
                schema=ExtractionResult,
                max_retries=max_retries,
                json_schema=wire_schema,
            )
        except ProviderUnavailableError:
            raise
        except ProviderError as exc:
            # one bad chunk (timeout, runaway or invalid output) must not discard the rest
            span = f"{chunk[0].start:.0f}s-{chunk[-1].end:.0f}s"
            outcome.failed_chunks.append(f"segments {span}: {exc.message}")
            continue
        chunk_ids = {s.id for s in chunk}
        for item in result.instructions:
            if item.segment_id not in chunk_ids or not _evidence_supported(item, by_id):
                outcome.rejected.append(
                    f"{item.type} at segment {item.segment_id}: evidence not found in transcript"
                )
                continue
            reason = _check_type_specific(item)
            if reason:
                outcome.rejected.append(f"{item.type} at segment {item.segment_id}: {reason}")
                continue
            outcome.instructions.append(
                to_instruction(item, by_id[item.segment_id], idx, llm.model, tuning_hint)
            )
            idx += 1
    return outcome
