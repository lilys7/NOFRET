import json
from typing import Any

import pytest

from app.ai.errors import ProviderOutputError
from app.ai.interfaces import Transcript, TranscriptSegment
from app.ai.structured import generate_structured
from app.music.tuning import PRESETS, STANDARD
from app.pipelines.speech.extractor import chunk_segments, extract_with_llm
from app.pipelines.speech.normalize import normalize_string_reference
from app.pipelines.speech.rules import extract_rule_based
from app.pipelines.speech.schemas import ExtractionResult


def transcript(*texts: str) -> Transcript:
    segs = [
        TranscriptSegment(id=i, start=i * 5.0, end=i * 5.0 + 4.5, text=t)
        for i, t in enumerate(texts)
    ]
    return Transcript(provider="test", model="test", language="en", duration=None, segments=segs)


class FakeLLM:
    """returns queued json strings; records prompts."""

    name = "fake"
    model = "fake-1"

    def __init__(self, *responses: str) -> None:
        self.responses = list(responses)
        self.prompts: list[str] = []

    def complete_json(self, *, system: str, prompt: str, json_schema: dict[str, Any]) -> str:
        self.prompts.append(prompt)
        return self.responses.pop(0)


class TestStringReferences:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("high E", (1,)),
            ("the low E string", (6,)),
            ("third string", (3,)),
            ("string 5", (5,)),
            ("3rd string", (3,)),
            ("G string", (3,)),
            ("B string", (2,)),
            ("thinnest string", (1,)),
            ("thickest string", (6,)),
        ],
    )
    def test_standard(self, text: str, expected: tuple[int, ...]) -> None:
        ref = normalize_string_reference(text, STANDARD)
        assert ref.numbers == expected and not ref.ambiguous

    def test_top_string_is_ambiguous(self) -> None:
        ref = normalize_string_reference("top string", STANDARD)
        assert ref.ambiguous and set(ref.numbers) == {1, 6}

    def test_letter_names_follow_tuning(self) -> None:
        dadgad = PRESETS["dadgad"]
        ref = normalize_string_reference("D string", dadgad)
        assert ref.ambiguous and set(ref.numbers) == {1, 4, 6}
        assert normalize_string_reference("low D", dadgad).numbers == (6,)
        assert normalize_string_reference("high D", dadgad).numbers == (1,)
        assert normalize_string_reference("A string", STANDARD).numbers == (5,)

    def test_unrecognized(self) -> None:
        ref = normalize_string_reference("the shiny one", STANDARD)
        assert ref.ambiguous and ref.numbers == ()


class TestRuleBased:
    def test_spec_example(self) -> None:
        t = transcript(
            "We're tuning to DADGAD.",
            "Put your capo on the second fret.",
            "The intro starts with a Dsus2 shape.",
        )
        found = extract_rule_based(t)
        tuning = [i for i in found if i.type == "tuning"]
        capo = [i for i in found if i.type == "capo"]
        assert tuning[0].tuning_name == "dadgad" and tuning[0].t_start == 0.0
        assert capo[0].capo_fret == 2 and capo[0].t_start == 5.0
        assert all(i.source == "transcript_explicit" for i in found)

    @pytest.mark.parametrize(
        ("text", "fret"),
        [
            ("capo on 3", 3),
            ("put the capo at the fifth fret", 5),
            ("capo 7 for this one", 7),
            ("you don't need a capo", 0),
        ],
    )
    def test_capo_phrasings(self, text: str, fret: int) -> None:
        found = extract_rule_based(transcript(text))
        assert [i.capo_fret for i in found if i.type == "capo"] == [fret]

    @pytest.mark.parametrize(
        ("text", "name"),
        [
            ("So from the top it should be D, A, D, F sharp, A, D. And then", "open_d"),
            ("tune to D A D G A D", "dadgad"),
            ("strings are E flat, A flat, D flat, G flat, B flat, E flat", "half_step_down"),
        ],
    )
    def test_spelled_out_tuning(self, text: str, name: str) -> None:
        found = [i for i in extract_rule_based(transcript(text)) if i.type == "tuning"]
        assert found and found[0].tuning_name == name

    def test_article_a_is_not_a_note(self) -> None:
        text = "I play a D, then a G, then a C and a D and an E and a G"
        assert [i for i in extract_rule_based(transcript(text)) if i.type == "tuning"] == []

    def test_no_invented_capo(self) -> None:
        assert extract_rule_based(transcript("play the third fret on the g string")) == []


class TestStructuredGeneration:
    def test_retries_invalid_json_then_succeeds(self) -> None:
        llm = FakeLLM("not json", json.dumps({"instructions": []}))
        result = generate_structured(llm, system="s", prompt="p", schema=ExtractionResult)
        assert result.instructions == []
        assert "previous answer was invalid" in llm.prompts[1]

    def test_gives_up_after_retries(self) -> None:
        llm = FakeLLM("{}", "{}", "{}")
        with pytest.raises(ProviderOutputError):
            generate_structured(llm, system="s", prompt="p", schema=ExtractionResult, max_retries=2)


NULL_FIELDS = dict.fromkeys(
    [
        "chord",
        "chords",
        "tuning_name",
        "tuning_notes",
        "capo_fret",
        "string_ref",
        "fret",
        "finger",
        "technique",
        "section",
        "pattern",
        "tempo_bpm",
    ]
)


class TestLLMExtraction:
    def _run(self, t: Transcript, items: list[dict[str, Any]]):  # type: ignore[no-untyped-def]
        full = [{**NULL_FIELDS, **item} for item in items]
        return extract_with_llm(t, FakeLLM(json.dumps({"instructions": full})))

    def test_missing_keys_fail_validation(self) -> None:
        partial = {"type": "capo", "segment_id": 0, "evidence": "capo on 2", "explicit": True}
        llm = FakeLLM(*[json.dumps({"instructions": [partial]})] * 3)
        outcome = extract_with_llm(transcript("capo on 2"), llm)
        assert outcome.instructions == [] and len(outcome.failed_chunks) == 1

    def test_valid_instructions_are_kept_and_normalized(self) -> None:
        t = transcript(
            "The intro starts with a Dsus2 shape.",
            "Keep your index finger on the third string, second fret.",
        )
        outcome = self._run(
            t,
            [
                {
                    "type": "chord",
                    "segment_id": 0,
                    "evidence": "a Dsus2 shape",
                    "explicit": True,
                    "chord": "Dsus2",
                },
                {
                    "type": "finger_placement",
                    "segment_id": 1,
                    "evidence": "index finger on the third string, second fret",
                    "explicit": True,
                    "string_ref": "third string",
                    "fret": 2,
                    "finger": "index",
                },
            ],
        )
        assert outcome.rejected == []
        chord, placement = outcome.instructions
        assert chord.chord == "Dsus2" and chord.chord_valid and chord.t_start == 0.0
        assert placement.string_numbers == [3] and placement.fret == 2
        assert placement.t_start == 5.0 and placement.source == "transcript_explicit"

    def test_fields_from_other_types_are_discarded(self) -> None:
        t = transcript("put your capo on the second fret")
        outcome = self._run(
            t,
            [
                {
                    "type": "capo",
                    "segment_id": 0,
                    "evidence": "capo on the second fret",
                    "explicit": True,
                    "capo_fret": 2,
                    "string_ref": "third string",
                    "fret": 2,
                    "finger": "index",
                }
            ],
        )
        capo = outcome.instructions[0]
        assert capo.capo_fret == 2
        assert capo.fret is None and capo.finger is None and capo.string_numbers == []

    def test_unspoken_fret_rejected(self) -> None:
        t = transcript("Thumb, thumb. Do it again.")
        outcome = self._run(
            t,
            [
                {
                    "type": "finger_placement",
                    "segment_id": 0,
                    "evidence": "Thumb, thumb",
                    "explicit": False,
                    "string_ref": "third string",
                    "fret": 3,
                    "finger": "thumb",
                }
            ],
        )
        assert outcome.instructions == []
        assert "not mentioned" in outcome.rejected[0]

    def test_spoken_fret_word_accepted(self) -> None:
        t = transcript("put your index on the fifth fret of the B string")
        outcome = self._run(
            t,
            [
                {
                    "type": "finger_placement",
                    "segment_id": 0,
                    "evidence": "index on the fifth fret of the B string",
                    "explicit": True,
                    "string_ref": "B string",
                    "fret": 5,
                    "finger": "index",
                }
            ],
        )
        assert outcome.instructions[0].string_numbers == [2]

    def test_counted_from_top_is_ambiguous(self) -> None:
        t = transcript("reach up to 12 on the third string from the top")
        outcome = self._run(
            t,
            [
                {
                    "type": "finger_placement",
                    "segment_id": 0,
                    "evidence": "reach up to 12 on the third string from the top",
                    "explicit": True,
                    "string_ref": "third string",
                    "fret": 12,
                }
            ],
        )
        inst = outcome.instructions[0]
        assert inst.string_ambiguous and inst.string_numbers == [4, 3]

    def test_counting_is_not_a_section(self) -> None:
        t = transcript("one, two, three, four, now the chorus")
        outcome = self._run(
            t,
            [
                {
                    "type": "section",
                    "segment_id": 0,
                    "evidence": "one, two, three, four",
                    "explicit": False,
                    "section": "one, two, three, four",
                },
                {
                    "type": "section",
                    "segment_id": 0,
                    "evidence": "now the chorus",
                    "explicit": True,
                    "section": "Chorus",
                },
            ],
        )
        assert [i.section for i in outcome.instructions] == ["Chorus"]

    def test_section_must_be_named_in_evidence(self) -> None:
        t = transcript("and a little bit faster")
        outcome = self._run(
            t,
            [
                {
                    "type": "section",
                    "segment_id": 0,
                    "evidence": "a little bit faster",
                    "explicit": False,
                    "section": "The Chorus",
                }
            ],
        )
        assert outcome.instructions == []

    def test_fabricated_evidence_is_rejected(self) -> None:
        t = transcript("Let's get started with the intro.")
        outcome = self._run(
            t,
            [
                {
                    "type": "capo",
                    "segment_id": 0,
                    "evidence": "capo on the fourth fret",
                    "explicit": True,
                    "capo_fret": 4,
                }
            ],
        )
        assert outcome.instructions == [] and len(outcome.rejected) == 1

    def test_capo_without_capo_word_rejected(self) -> None:
        t = transcript("Play it on the second fret.")
        outcome = self._run(
            t,
            [
                {
                    "type": "capo",
                    "segment_id": 0,
                    "evidence": "on the second fret",
                    "explicit": False,
                    "capo_fret": 2,
                }
            ],
        )
        assert outcome.instructions == []

    def test_unknown_segment_rejected(self) -> None:
        outcome = self._run(
            transcript("hello"),
            [
                {
                    "type": "chord",
                    "segment_id": 9,
                    "evidence": "hello",
                    "explicit": True,
                    "chord": "C",
                }
            ],
        )
        assert outcome.instructions == []

    def test_inferred_flag_preserved(self) -> None:
        t = transcript("this part kind of sounds like a G to me")
        outcome = self._run(
            t,
            [
                {
                    "type": "chord",
                    "segment_id": 0,
                    "evidence": "sounds like a G",
                    "explicit": False,
                    "chord": "G",
                }
            ],
        )
        assert outcome.instructions[0].source == "transcript_inferred"

    def test_invalid_chord_symbol_kept_but_flagged(self) -> None:
        t = transcript("now play the funky chord")
        outcome = self._run(
            t,
            [
                {
                    "type": "chord",
                    "segment_id": 0,
                    "evidence": "the funky chord",
                    "explicit": True,
                    "chord": "funky",
                }
            ],
        )
        assert outcome.instructions[0].chord_valid is False

    def test_failed_chunk_does_not_discard_others(self) -> None:
        good = {
            **NULL_FIELDS,
            "type": "capo",
            "segment_id": 1,
            "evidence": "capo on 2",
            "explicit": True,
            "capo_fret": 2,
        }
        llm = FakeLLM("garbage", "garbage", json.dumps({"instructions": [good]}))
        t = transcript("x" * 3000, "capo on 2")
        outcome = extract_with_llm(t, llm, max_chars=3000, max_retries=1)
        assert len(outcome.failed_chunks) == 1
        assert [i.capo_fret for i in outcome.instructions] == [2]

    def test_chunking(self) -> None:
        t = transcript(*["x" * 100] * 50)
        chunks = chunk_segments(t.segments, max_chars=1000)
        assert len(chunks) > 1
        assert sum(len(c) for c in chunks) == 50
