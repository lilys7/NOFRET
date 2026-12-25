from app.ai.interfaces import NoteEvent
from app.music.fingering import NoteIn, optimize_fingering
from app.music.tab import build_arrangement, measure_boundaries, render_ascii
from app.music.tuning import STANDARD
from app.pipelines import reconcile
from app.pipelines.ir import ChordEstimate, Instruction


def inst(n: int, kind: str, t: float = 0.0, **kw) -> Instruction:  # type: ignore[no-untyped-def]
    return Instruction(
        id=f"i{n}",
        type=kind,
        source="transcript_explicit",
        method="rule",
        segment_id=n,
        t_start=t,
        t_end=t + 2,
        evidence="x",
        **kw,
    )


class TestResolve:
    def test_default_tuning_and_no_capo(self) -> None:
        tuning, t, conflicts = reconcile.resolve_tuning([])
        capo, capo_conflicts = reconcile.resolve_capo([])
        assert tuning.status == "assumed_default" and t == STANDARD
        assert capo.status == "not_stated" and capo.fret == 0
        assert conflicts == capo_conflicts == []

    def test_explicit_tuning(self) -> None:
        dadgad = [38, 45, 50, 55, 57, 62][::-1]
        resolved, t, conflicts = reconcile.resolve_tuning(
            [inst(0, "tuning", tuning_name="dadgad", tuning_open_midi=dadgad)]
        )
        assert resolved.status == "explicit" and t.name == "dadgad" and not conflicts

    def test_conflicting_capo_kept(self) -> None:
        capo, conflicts = reconcile.resolve_capo(
            [
                inst(0, "capo", 1.0, capo_fret=2),
                inst(1, "capo", 5.0, capo_fret=2),
                inst(2, "capo", 9.0, capo_fret=4),
            ]
        )
        assert capo.fret == 2 and capo.status == "conflicting"
        assert len(capo.candidates) == 2 and conflicts[0].kind == "capo"
        assert set(conflicts[0].instruction_ids) == {"i0", "i1", "i2"}

    def test_audio_below_range_flags_conflict(self) -> None:
        notes = [NoteEvent(start=i, end=i + 0.5, pitch_midi=38, amplitude=0.8) for i in range(5)]
        conflicts = reconcile.audio_range_conflicts(notes, STANDARD, capo=0)
        assert conflicts and conflicts[0].kind == "tuning_audio_range"

    def test_chord_conflict_accounts_for_capo(self) -> None:
        stated = [inst(0, "chord", 10.0, chord="G", chord_valid=True)]
        audio_a = [ChordEstimate(start=10.0, end=14.0, label="A", score=0.9)]
        # g shape with capo 2 sounds as a: no conflict
        assert reconcile.chord_conflicts(stated, audio_a, capo=2) == []
        # same audio without capo: conflict
        assert reconcile.chord_conflicts(stated, audio_a, capo=0)[0].kind == "chord"

    def test_placement_evidence_needs_unambiguous_string(self) -> None:
        ok = inst(0, "finger_placement", 3.0, string_numbers=[3], fret=2)
        ambiguous = inst(
            1, "finger_placement", 3.0, string_numbers=[1, 6], fret=2, string_ambiguous=True
        )
        evidence = reconcile.placement_evidence([ok, ambiguous])
        assert len(evidence) == 1 and evidence[0].position.string == 3


class TestTab:
    def test_measure_boundaries_from_beats(self) -> None:
        beats = [0.5 * i for i in range(1, 17)]
        bounds = measure_boundaries(beats, end_time=9.0)
        assert bounds[0] == (0.0, 0.5)
        assert bounds[1] == (0.5, 2.5)
        assert bounds[-1][1] == 9.0

    def test_measure_boundaries_fallback(self) -> None:
        assert measure_boundaries([], end_time=5.0) == [(0.0, 2.0), (2.0, 4.0), (4.0, 5.0)]

    def test_arrangement_and_render(self) -> None:
        notes = [
            NoteIn(0.1 + i * 0.5, 0.5 + i * 0.5, p, 0.8) for i, p in enumerate([45, 50, 55, 59])
        ]
        assigned = optimize_fingering(notes, STANDARD, capo=0).assigned
        arr = build_arrangement(
            assigned,
            STANDARD,
            0,
            beat_times=[],
            tempo_bpm=None,
            end_time=2.2,
            sections=[("Intro", 0.0)],
        )
        assert arr.fret_reference == "relative_to_capo"
        all_notes = [n for s in arr.sections for m in s.measures for n in m.notes]
        assert [(n.string, n.fret) for n in all_notes] == [(5, 0), (4, 0), (3, 0), (2, 0)]
        text = render_ascii(arr)
        assert "[Intro]" in text and "no capo" in text
        restored = type(arr).model_validate_json(arr.model_dump_json())
        assert restored == arr

    def test_low_confidence_measure_flagged(self) -> None:
        assigned = optimize_fingering([NoteIn(0.1, 0.4, 50, 0.1)], STANDARD).assigned
        arr = build_arrangement(assigned, STANDARD, 0, beat_times=[], tempo_bpm=None, end_time=1)
        assert arr.sections[0].measures[0].needs_review
