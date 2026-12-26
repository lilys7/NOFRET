"""chunk merging, repeated patterns, and first note metrics."""

from pathlib import Path

import numpy as np
import soundfile as sf

from app.ai.interfaces import NoteEvent, NoteTranscription
from app.pipelines.audio.analysis import merge_notes, transcribe_notes_chunked
from app.pipelines.audio.patterns import detect_repeated_patterns
from eval.note_metrics import note_onset_metrics


def _note(start: float, pitch: int, amplitude: float = 0.7) -> NoteEvent:
    return NoteEvent(start=start, end=start + 0.3, pitch_midi=pitch, amplitude=amplitude)


def test_merge_notes_drops_chunk_overlap_duplicates() -> None:
    merged = merge_notes(
        [
            _note(1.00, 45, 0.6),
            _note(1.02, 45, 0.9),
            _note(1.40, 52, 0.7),
        ]
    )
    assert [note.pitch_midi for note in merged] == [45, 52]
    assert merged[0].amplitude == 0.9


def test_detect_repeated_patterns_finds_a_repeated_figure() -> None:
    notes = [
        _note(0.0, 45),
        _note(0.4, 52),
        _note(0.8, 57),
        _note(1.2, 45),
        _note(1.6, 52),
        _note(2.0, 57),
    ]
    patterns = detect_repeated_patterns(notes)
    assert patterns
    assert patterns[0].pitches[:3] == [45, 52, 57]
    assert patterns[0].occurrences >= 2


def test_note_onset_metrics_match_same_pitch_and_time() -> None:
    reference = [_note(0.25, 45), _note(0.85, 52)]
    predicted = [_note(0.27, 45), _note(1.50, 60)]
    metrics = note_onset_metrics(predicted, reference)
    assert metrics.matched == 1
    assert metrics.precision == 0.5
    assert metrics.recall == 0.5
    assert metrics.f1 == 0.5


class CountingNotes:
    name = "fake"
    model = "fake"

    def __init__(self) -> None:
        self.calls = 0

    def transcribe_notes(self, audio_path: Path) -> NoteTranscription:
        self.calls += 1
        return NoteTranscription(
            provider=self.name,
            model=self.model,
            notes=[NoteEvent(start=0.1, end=0.2, pitch_midi=45, amplitude=0.5)],
        )


def test_transcribe_notes_chunked_offsets_later_chunks(tmp_path: Path) -> None:
    wav = tmp_path / "long.wav"
    sf.write(wav, np.zeros(22050 * 3, dtype=np.float32), 22050)
    model = CountingNotes()
    notes = transcribe_notes_chunked(wav, model, chunk_seconds=1.0, overlap_seconds=0.2)
    assert model.calls >= 2
    assert any(note.start >= 0.8 for note in notes)
