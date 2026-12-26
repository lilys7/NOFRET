import pytest

from app.music.chords import Voicing, check_voicing, identify_chords, parse_chord
from app.music.diagrams import diagram_from_voicing, suggest_voicings
from app.music.fingering import NoteIn, PositionEvidence, optimize_fingering
from app.music.fretboard import (
    FretPosition,
    InvalidPositionError,
    positions_for_pitch,
    sounding_pitch,
)
from app.music.patterns import parse_pattern
from app.music.pitch import midi_to_name, note_to_midi, pitch_class
from app.music.serialize import UnsupportedTabVersionError, dump_arrangement, load_arrangement
from app.music.tab import TabArrangement, beats_for_measure, build_arrangement
from app.music.tuning import PRESETS, STANDARD, Tuning, resolve_tuning, strings_with_pitch_class


class TestPitch:
    def test_note_to_midi(self) -> None:
        assert note_to_midi("E2") == 40
        assert note_to_midi("A4") == 69
        assert note_to_midi("Eb4") == 63
        assert note_to_midi("C#3") == 49

    def test_midi_to_name_round_trip(self) -> None:
        for m in range(36, 90):
            assert note_to_midi(midi_to_name(m)) == m

    def test_pitch_class_enharmonics(self) -> None:
        assert pitch_class("F#") == pitch_class("Gb") == 6


class TestTuning:
    def test_standard_string_numbering(self) -> None:
        assert STANDARD.open_pitch(1) == 64  # high e
        assert STANDARD.open_pitch(6) == 40  # low e

    @pytest.mark.parametrize(
        ("preset", "low_to_high"),
        [
            ("drop_d", [38, 45, 50, 55, 59, 64]),
            ("dadgad", [38, 45, 50, 55, 57, 62]),
            ("open_d", [38, 45, 50, 54, 57, 62]),
            ("open_g", [38, 43, 50, 55, 59, 62]),
            ("half_step_down", [39, 44, 49, 54, 58, 63]),
            ("whole_step_down", [38, 43, 48, 53, 57, 62]),
        ],
    )
    def test_presets(self, preset: str, low_to_high: list[int]) -> None:
        assert list(reversed(PRESETS[preset].open_midi)) == low_to_high

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("DADGAD", "dadgad"),
            ("D A D G A D", "dadgad"),
            ("drop D", "drop_d"),
            ("Drop D tuning", "drop_d"),
            ("half step down", "half_step_down"),
            ("standard", "standard"),
            ("EADGBE", "standard"),
            ("Eb Ab Db Gb Bb Eb", "half_step_down"),
        ],
    )
    def test_resolve_tuning(self, text: str, expected: str) -> None:
        tuning = resolve_tuning(text)
        assert tuning is not None
        assert tuning.name == expected

    def test_custom_tuning(self) -> None:
        tuning = resolve_tuning("CGCGCE")
        assert tuning is not None
        assert list(reversed(tuning.open_midi)) == [36, 43, 48, 55, 60, 64]

    def test_unknown_tuning(self) -> None:
        assert resolve_tuning("some weird tuning") is None

    def test_strings_with_pitch_class(self) -> None:
        assert strings_with_pitch_class(STANDARD, "G") == [3]
        assert strings_with_pitch_class(PRESETS["dadgad"], "D") == [1, 4, 6]


class TestCapoAndMapping:
    def test_sounding_pitch_with_capo(self) -> None:
        # capo 2, open low e string sounds f#2
        assert sounding_pitch(STANDARD, FretPosition(6, 0), capo=2) == 42
        # capo 2, "second fret" on string 3 is absolute fret 4 -> b3
        assert sounding_pitch(STANDARD, FretPosition(3, 2), capo=2) == 59

    def test_capo_not_applied_twice(self) -> None:
        pitch = sounding_pitch(STANDARD, FretPosition(1, 3), capo=3)
        positions = positions_for_pitch(pitch, STANDARD, capo=3)
        assert FretPosition(1, 3) in positions
        for p in positions:
            assert sounding_pitch(STANDARD, p, capo=3) == pitch

    def test_positions_for_middle_c(self) -> None:
        positions = positions_for_pitch(60, STANDARD)
        assert set(positions) == {
            FretPosition(2, 1),
            FretPosition(3, 5),
            FretPosition(4, 10),
            FretPosition(5, 15),
            FretPosition(6, 20),
        }

    def test_positions_respect_capo_and_range(self) -> None:
        # below the capo'd low string: unplayable
        assert positions_for_pitch(40, STANDARD, capo=2) == []
        # very high pitch beyond fret 22 on every string
        assert positions_for_pitch(64 + 23, STANDARD) == []

    def test_alternate_tuning_mapping(self) -> None:
        dadgad = PRESETS["dadgad"]
        assert FretPosition(6, 0) in positions_for_pitch(38, dadgad)
        assert positions_for_pitch(38, STANDARD) == []

    @pytest.mark.parametrize("bad", [FretPosition(0, 1), FretPosition(7, 1), FretPosition(1, -1)])
    def test_invalid_positions_rejected(self, bad: FretPosition) -> None:
        with pytest.raises(InvalidPositionError):
            sounding_pitch(STANDARD, bad)

    def test_invalid_capo_rejected(self) -> None:
        with pytest.raises(InvalidPositionError):
            positions_for_pitch(60, STANDARD, capo=13)


class TestChords:
    @pytest.mark.parametrize(
        ("symbol", "pcs"),
        [
            ("C", {0, 4, 7}),
            ("Am", {9, 0, 4}),
            ("Dsus2", {2, 4, 9}),
            ("G7", {7, 11, 2, 5}),
            ("F#m7", {6, 9, 1, 4}),
            ("Cmaj7", {0, 4, 7, 11}),
            ("G/B", {7, 11, 2}),
        ],
    )
    def test_parse(self, symbol: str, pcs: set[int]) -> None:
        assert parse_chord(symbol).pitch_classes == pcs

    def test_open_chords_validate(self) -> None:
        g = Voicing({6: 3, 5: 2, 4: 0, 3: 0, 2: 0, 1: 3})
        check = check_voicing(g, STANDARD, chord=parse_chord("G"))
        assert check.playable and check.matches_chord

        dsus2 = Voicing({6: None, 5: None, 4: 0, 3: 2, 2: 3, 1: 0})
        assert check_voicing(dsus2, STANDARD, chord=parse_chord("Dsus2")).matches_chord

    def test_barre_chord(self) -> None:
        f = Voicing({6: 1, 5: 3, 4: 3, 3: 2, 2: 1, 1: 1})
        check = check_voicing(f, STANDARD, chord=parse_chord("F"))
        assert check.uses_barre and check.playable and check.matches_chord

    def test_wrong_voicing_detected(self) -> None:
        c_shape = Voicing({5: 3, 4: 2, 3: 0, 2: 1, 1: 0})
        check = check_voicing(c_shape, STANDARD, chord=parse_chord("G"))
        assert not check.matches_chord

    def test_impossible_stretch(self) -> None:
        stretch = Voicing({6: 1, 1: 9})
        assert not check_voicing(stretch, STANDARD).playable

    def test_capo_shape_vs_sounding(self) -> None:
        # a g shape with capo 2 sounds as a
        g_shape = Voicing({6: 3, 5: 2, 4: 0, 3: 0, 2: 0, 1: 3})
        assert check_voicing(g_shape, STANDARD, capo=2, chord=parse_chord("A")).matches_chord
        assert parse_chord("G").transpose(2).symbol == "A"

    def test_identify(self) -> None:
        assert identify_chords({0, 4, 7})[0].symbol == "C"
        assert identify_chords({9, 0, 4})[0].symbol == "Am"


class TestDiagrams:
    def test_open_c_diagram_is_found(self) -> None:
        diagrams = suggest_voicings("C", STANDARD)
        shapes = {tuple(item.frets) for item in diagrams}
        assert (None, 3, 2, 0, 1, 0) in shapes
        first = diagrams[0]
        assert first.symbol == "C"
        sounding = [pitch for pitch in first.sounding_midi if pitch is not None]
        assert sounding[0] % 12 == parse_chord("C").root_pc

    def test_f_barre_diagram_is_playable(self) -> None:
        diagrams = suggest_voicings("F", STANDARD)
        assert diagrams
        assert any(item.uses_barre for item in diagrams)

    def test_capo_changes_sounding_diagram_pitches(self) -> None:
        g_shape = Voicing({6: 3, 5: 2, 4: 0, 3: 0, 2: 0, 1: 3})
        diagram = diagram_from_voicing(g_shape, parse_chord("A"), STANDARD, capo=2)
        assert diagram is not None
        sounding = [pitch for pitch in diagram.sounding_midi if pitch is not None]
        assert sounding
        assert {pitch % 12 for pitch in sounding} <= parse_chord("A").pitch_classes

    def test_drop_d_changes_available_shapes(self) -> None:
        diagrams = suggest_voicings("D", PRESETS["drop_d"])
        assert diagrams
        assert any(item.frets[0] == 0 for item in diagrams)


class TestPatterns:
    def test_strum_pattern(self) -> None:
        pattern = parse_pattern("D D U U D U")
        assert pattern.kind == "strum"
        assert [stroke.kind for stroke in pattern.strokes] == [
            "down",
            "down",
            "up",
            "up",
            "down",
            "up",
        ]

    def test_picking_pattern(self) -> None:
        pattern = parse_pattern("p i m a")
        assert pattern.kind == "pick"
        assert [stroke.kind for stroke in pattern.strokes] == [
            "thumb",
            "index",
            "middle",
            "ring",
        ]


class TestFingering:
    def test_open_strings_preferred_without_evidence(self) -> None:
        notes = [NoteIn(i * 0.5, i * 0.5 + 0.4, p) for i, p in enumerate([45, 50, 55])]
        result = optimize_fingering(notes, STANDARD)
        assert [(a.position.string, a.position.fret) for a in result.assigned] == [
            (5, 0),
            (4, 0),
            (3, 0),
        ]

    def test_evidence_overrides_easiest_choice(self) -> None:
        # instructor says play this b3 on string 3, fret 4 instead of the open b string
        notes = [NoteIn(1.0, 1.5, 59)]
        evidence = [PositionEvidence(0.0, 10.0, FretPosition(3, 4), source="transcript_explicit")]
        plain = optimize_fingering(notes, STANDARD)
        guided = optimize_fingering(notes, STANDARD, evidence=evidence)
        assert plain.assigned[0].position == FretPosition(2, 0)
        assert guided.assigned[0].position == FretPosition(3, 4)

    def test_chord_group_uses_distinct_strings(self) -> None:
        g_chord = [43, 47, 50, 55, 59, 67]
        result = optimize_fingering([NoteIn(0.0, 1.0, p) for p in g_chord], STANDARD)
        strings = [a.position.string for a in result.assigned]
        assert len(set(strings)) == len(strings) == 6
        assert not result.dropped and not result.unplayable

    def test_out_of_range_notes_reported(self) -> None:
        result = optimize_fingering([NoteIn(0.0, 0.5, 30)], STANDARD)
        assert result.unplayable and not result.assigned

    def test_deterministic(self) -> None:
        notes = [NoteIn(i * 0.25, i * 0.25 + 0.2, 52 + (i * 5) % 14) for i in range(40)]
        a = optimize_fingering(notes, STANDARD)
        b = optimize_fingering(notes, STANDARD)
        assert [x.position for x in a.assigned] == [x.position for x in b.assigned]

    def test_custom_tuning_object(self) -> None:
        tuning = Tuning.from_note_names(["C", "G", "C", "G", "C", "E"])
        result = optimize_fingering([NoteIn(0, 1, 36)], tuning)
        assert result.assigned[0].position == FretPosition(6, 0)

    def test_capo_keeps_relative_frets(self) -> None:
        # f#2 is the open low string when the capo is on fret 2
        result = optimize_fingering([NoteIn(0.0, 0.4, 42)], STANDARD, capo=2)
        assert result.assigned[0].position == FretPosition(6, 0)


class TestNotationSerialization:
    def test_beats_group_notes(self) -> None:
        notes = [
            NoteIn(0.1, 0.3, 45, 0.8),
            NoteIn(0.6, 0.8, 50, 0.8),
            NoteIn(1.1, 1.3, 55, 0.8),
        ]
        assigned = optimize_fingering(notes, STANDARD).assigned
        arrangement = build_arrangement(
            assigned,
            STANDARD,
            0,
            beat_times=[0.0, 0.5, 1.0, 1.5],
            tempo_bpm=120,
            end_time=1.6,
        )
        beats = [
            beat
            for section in arrangement.sections
            for measure in section.measures
            for beat in measure.beats
        ]
        assert len(beats) >= 3
        assert [note.pitch_midi for beat in beats for note in beat.notes] == [45, 50, 55]

    def test_round_trip_json(self) -> None:
        assigned = optimize_fingering([NoteIn(0.1, 0.4, 45, 0.8)], STANDARD).assigned
        arrangement = build_arrangement(
            assigned,
            STANDARD,
            0,
            beat_times=[],
            tempo_bpm=None,
            end_time=1.0,
            chord_diagrams=suggest_voicings("C", STANDARD, limit=1),
            patterns=[parse_pattern("D D U U D U")],
        )
        restored = load_arrangement(dump_arrangement(arrangement))
        assert restored == arrangement
        assert restored.schema_version == "0.3.0"
        assert restored.patterns[0].strokes[0].kind == "down"

    def test_loads_prior_minor_schema(self) -> None:
        payload = TabArrangement(
            schema_version="0.1.0",
            tuning_name="standard",
            tuning_open_midi=list(STANDARD.open_midi),
            capo=0,
            sections=[],
        )
        restored = load_arrangement(payload.model_dump_json())
        assert restored.schema_version == "0.1.0"
        assert restored.chord_diagrams == []
        assert restored.setup_windows == []

    def test_loads_0_2_0_schema(self) -> None:
        payload = TabArrangement(
            schema_version="0.2.0",
            tuning_name="standard",
            tuning_open_midi=list(STANDARD.open_midi),
            capo=2,
            sections=[],
        )
        restored = load_arrangement(payload.model_dump_json())
        assert restored.schema_version == "0.2.0"
        assert restored.capo == 2

    def test_rejects_unknown_schema(self) -> None:
        payload = TabArrangement(
            schema_version="9.0.0",
            tuning_name="standard",
            tuning_open_midi=list(STANDARD.open_midi),
            capo=0,
            sections=[],
        )
        with pytest.raises(UnsupportedTabVersionError):
            load_arrangement(payload.model_dump_json())

    def test_beats_for_measure_without_beat_times(self) -> None:
        beats = beats_for_measure(0.0, 2.0, [], [])
        assert len(beats) == 1
        assert beats[0].start == 0.0 and beats[0].end == 2.0
