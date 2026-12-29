from app.ai.interfaces import NoteEvent
from app.music.tab import TabArrangement, TabMeasure, TabNote, TabSection
from app.music.tuning import STANDARD
from app.pipelines.ir import (
    CapoObservation,
    ChordEstimate,
    FingerObservation,
    Instruction,
    UserCorrection,
    VisionFrame,
)
from app.pipelines.reconciliation.engine import reconcile
from app.pipelines.reconciliation.validate import validate_arrangement
from app.pipelines.setup import build_setup_timeline


def inst(n: int, kind: str, t: float = 0.0, **kw) -> Instruction:  # type: ignore[no-untyped-def]
    return Instruction(
        id=f"i{n}",
        type=kind,
        source="transcript_explicit",
        method="rule",
        segment_id=n,
        t_start=t,
        t_end=t + 2,
        evidence=kw.pop("evidence", "spoken"),
        **kw,
    )


def note(start: float, pitch: int, amplitude: float = 0.8) -> NoteEvent:
    return NoteEvent(start=start, end=start + 0.3, pitch_midi=pitch, amplitude=amplitude)


class TestReconcile:
    def test_shared_record_keeps_every_source(self) -> None:
        result = reconcile(
            instructions=[
                inst(
                    0, "tuning", tuning_name="standard", tuning_open_midi=list(STANDARD.open_midi)
                ),
                inst(1, "finger_placement", 0.1, string_numbers=[5], fret=0),
            ],
            notes=[note(0.1, 45)],
            chords=[ChordEstimate(start=0.0, end=1.0, label="A", score=0.7)],
            frames=[],
            duration=2.0,
        )
        sources = {item.source for item in result.evidence}
        assert "transcript_explicit" in sources
        assert "audio_detected" in sources
        assert result.schema_version == "0.1.0"
        assert result.ir_schema_version == "0.4.0"
        assert result.arrangement is not None
        assert result.validation.ok
        assert result.confidence_calibrated is False

    def test_conflicts_are_kept(self) -> None:
        result = reconcile(
            instructions=[
                inst(0, "chord", 0.1, chord="G", chord_valid=True, evidence="play G"),
            ],
            notes=[note(0.1, 45)],
            chords=[ChordEstimate(start=0.0, end=1.0, label="A", score=0.9)],
            frames=[],
            duration=2.0,
        )
        assert any(item.kind == "chord" for item in result.conflicts)
        assert result.needs_review

    def test_missing_vision_is_graceful(self) -> None:
        result = reconcile(
            instructions=[],
            notes=[note(0.1, 40)],
            chords=[],
            frames=[],
            duration=1.0,
            vision_status="unavailable",
        )
        assert result.arrangement is not None
        assert result.vision_used_for_ranking is False
        assert any(item.source == "vision" for item in result.missing_evidence)

    def test_uncertain_vision_does_not_choose_frets(self) -> None:
        frame = VisionFrame(
            t=0.1,
            detections=[],
            fingers=[
                FingerObservation(
                    bbox=(1, 1, 2, 2),
                    confidence=0.9,
                    status="uncertain",
                    lane=2,
                    string_number=None,
                    visible_fret_index=1,
                )
            ],
            capo=CapoObservation(),
            suitable_for_tab=False,
        )
        plain = reconcile(
            instructions=[],
            notes=[note(0.1, 45)],
            chords=[],
            frames=[],
            duration=1.0,
        )
        with_vision = reconcile(
            instructions=[],
            notes=[note(0.1, 45)],
            chords=[],
            frames=[frame],
            duration=1.0,
            vision_status="succeeded",
        )
        assert with_vision.vision_used_for_ranking is False
        assert plain.notes[0].chosen_string == with_vision.notes[0].chosen_string
        assert plain.notes[0].chosen_fret == with_vision.notes[0].chosen_fret
        assert any(
            "not used to choose frets" in item.reason for item in with_vision.missing_evidence
        )

    def test_user_correction_overlays_setup_and_keeps_speech(self) -> None:
        instructions = [inst(0, "capo", 0.0, capo_fret=2, evidence="capo on the second fret")]
        windows, _ = build_setup_timeline(instructions, 4.0)
        assert windows[0].capo == 2
        result = reconcile(
            instructions=instructions,
            notes=[note(0.2, 42)],
            chords=[],
            frames=[],
            corrections=[
                UserCorrection(
                    id="c1",
                    kind="capo",
                    t_start=0.0,
                    t_end=4.0,
                    capo_fret=0,
                    note="no capo",
                )
            ],
            duration=4.0,
        )
        assert any(item.kind == "user_capo" for item in result.conflicts)
        assert any(item.ref == "i0" for item in result.evidence)
        assert result.user_correction_ids == ["c1"]
        assert result.arrangement is not None
        assert result.arrangement.capo == 0 or any(
            window.capo == 0 for window in result.arrangement.setup_windows
        )

    def test_missing_audio_skips_arrangement(self) -> None:
        result = reconcile(
            instructions=[inst(0, "capo", capo_fret=1)],
            notes=[],
            chords=[],
            frames=[],
            duration=2.0,
            audio_ok=False,
        )
        assert result.arrangement is None
        assert any(item.source == "audio" for item in result.missing_evidence)

    def test_low_margin_or_low_score_is_marked(self) -> None:
        result = reconcile(
            instructions=[],
            notes=[note(0.1, 52, amplitude=0.1)],
            chords=[],
            frames=[],
            duration=1.0,
        )
        assert result.notes
        assert result.notes[0].candidates
        assert result.notes[0].needs_review
        assert result.needs_review

    def test_playability_validation_catches_wrong_pitch(self) -> None:
        arrangement = TabArrangement(
            tuning_name="standard",
            tuning_open_midi=list(STANDARD.open_midi),
            capo=0,
            sections=[
                TabSection(
                    name="Full",
                    start=0.0,
                    measures=[
                        TabMeasure(
                            index=0,
                            start=0.0,
                            end=1.0,
                            notes=[
                                TabNote(
                                    string=6,
                                    fret=0,
                                    start=0.1,
                                    duration=0.2,
                                    pitch_midi=45,
                                )
                            ],
                        )
                    ],
                )
            ],
        )
        checked = validate_arrangement(arrangement, [])
        assert checked.ok is False
        assert checked.issues
