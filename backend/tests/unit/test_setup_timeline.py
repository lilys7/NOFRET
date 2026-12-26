from app.ai.interfaces import NoteEvent
from app.music.fretboard import FretPosition
from app.music.tuning import STANDARD
from app.pipelines import reconcile
from app.pipelines.ir import Instruction
from app.pipelines.setup import build_setup_timeline, window_at


def inst(n: int, kind: str, t: float = 0.0, **kw) -> Instruction:  # type: ignore[no-untyped-def]
    return Instruction(
        id=f"i{n}",
        type=kind,
        source="transcript_explicit",
        method="rule",
        segment_id=n,
        t_start=t,
        t_end=t + 2,
        evidence=kw.pop("evidence", "x"),
        **kw,
    )


OPEN_D = [62, 57, 54, 50, 45, 38]


class TestSetupTimeline:
    def test_real_lesson_pattern_carries_and_changes(self) -> None:
        windows, conflicts = build_setup_timeline(
            [
                inst(0, "capo", 12.94, capo_fret=1, evidence="capo on the first fret"),
                inst(1, "tuning", 12.94, tuning_name="open_d", tuning_open_midi=OPEN_D),
                inst(2, "capo", 42.64, capo_fret=0, evidence="Without the capo"),
                inst(3, "capo", 98.98, capo_fret=1, evidence="capo on the first fret"),
            ],
            duration=130.0,
        )
        assert [w.capo for w in windows] == [0, 1, 0, 1]
        assert windows[0].capo_status == "not_stated"
        assert windows[1].capo_status == "stated"
        assert windows[1].tuning_name == "open_d"
        assert windows[2].capo == 0 and windows[2].capo_status == "stated"
        assert windows[2].tuning_status == "carried"
        assert windows[3].capo == 1
        assert window_at(windows, 50.0).capo == 0
        assert any(c.kind == "capo" for c in conflicts)

    def test_missed_change_keeps_last_caught_setup(self) -> None:
        windows, _conflicts = build_setup_timeline(
            [inst(0, "capo", 12.94, capo_fret=1, evidence="capo on the first fret")],
            duration=80.0,
        )
        later = window_at(windows, 50.0)
        assert later.capo == 1
        assert later.capo_status == "stated"
        assert later.start == 12.94

    def test_duplicate_rule_and_llm_count_once(self) -> None:
        rule = inst(0, "capo", 10.0, capo_fret=2, evidence="capo on the second fret")
        llm = inst(1, "capo", 10.4, capo_fret=2, evidence="capo on the second fret")
        llm.method = "llm"
        llm.segment_id = 4
        rule.segment_id = 4
        windows, conflicts = build_setup_timeline([rule, llm], duration=20.0)
        assert [w.capo for w in windows] == [0, 2]
        assert conflicts == []

    def test_notes_follow_the_setup_in_effect(self) -> None:
        instructions = [
            inst(0, "capo", 0.0, capo_fret=2),
            inst(1, "capo", 5.0, capo_fret=0, evidence="without the capo"),
        ]
        windows, _ = build_setup_timeline(instructions, duration=10.0)
        notes = [
            NoteEvent(start=1.0, end=1.4, pitch_midi=42, amplitude=0.8),
            NoteEvent(start=6.0, end=6.4, pitch_midi=42, amplitude=0.8),
        ]
        arrangement = reconcile.build_tab(
            notes=notes,
            instructions=instructions,
            tuning=STANDARD,
            capo=2,
            beat_times=[],
            tempo_bpm=None,
            duration=10.0,
            audio_chords=[],
            speech_spans=[],
            warnings=[],
            windows=windows,
        )
        mapped = [n for section in arrangement.sections for m in section.measures for n in m.notes]
        by_start = {round(n.start, 1): (n.string, n.fret) for n in mapped}
        # f#2 is the open low string with capo 2, and fret 2 with no capo
        assert by_start[1.0] == (6, 0)
        assert by_start[6.0] == (6, 2)
        measures = [m for section in arrangement.sections for m in section.measures]
        assert any(m.start == 5.0 and m.capo == 0 for m in measures)
        assert FretPosition(6, 0).fret == 0
