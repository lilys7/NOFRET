"""audio pipeline: chunked note events, onsets, tempo, beats, chords, and repeated patterns."""

import itertools
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf
from numpy.typing import NDArray

from app.ai.interfaces import NoteEvent, NoteTranscriber
from app.music.pitch import pc_name
from app.pipelines.audio.patterns import RepeatedPattern, detect_repeated_patterns
from app.pipelines.ir import ChordEstimate

CHORD_HOP = 4096
MIN_CHORD_SIMILARITY = 0.6
NOTE_MERGE_SECONDS = 0.05


@dataclass
class AudioResult:
    notes: list[NoteEvent]
    tempo_bpm: float | None
    beat_times: list[float]
    chords: list[ChordEstimate]
    duration: float
    onset_times: list[float] = field(default_factory=list)
    patterns: list[RepeatedPattern] = field(default_factory=list)


def _templates() -> tuple[NDArray[np.float64], list[str]]:
    rows, labels = [], []
    for root in range(12):
        for suffix, intervals in (("", (0, 4, 7)), ("m", (0, 3, 7))):
            t = np.zeros(12)
            for i in intervals:
                t[(root + i) % 12] = 1.0
            rows.append(t / np.linalg.norm(t))
            labels.append(f"{pc_name(root)}{suffix}")
    return np.array(rows), labels


def estimate_chords(
    chroma: NDArray[np.float32],
    frame_times: NDArray[np.float64],
    windows: list[tuple[float, float]],
) -> list[ChordEstimate]:
    """major/minor template matching on mean chroma per window; 'N' marks no confident chord."""
    templates, labels = _templates()
    estimates: list[ChordEstimate] = []
    for start, end in windows:
        mask = (frame_times >= start) & (frame_times < end)
        if not mask.any():
            continue
        vec = chroma[:, mask].mean(axis=1)
        norm = np.linalg.norm(vec)
        if norm < 1e-6:
            continue
        sims = templates @ (vec / norm)
        best = int(np.argmax(sims))
        label = labels[best] if sims[best] >= MIN_CHORD_SIMILARITY else "N"
        score = round(float(sims[best]), 3)
        if estimates and estimates[-1].label == label and abs(estimates[-1].end - start) < 1e-3:
            prev = estimates[-1]
            estimates[-1] = prev.model_copy(update={"end": end, "score": max(prev.score, score)})
        else:
            estimates.append(ChordEstimate(start=start, end=end, label=label, score=score))
    return [e for e in estimates if e.label != "N"]


def merge_notes(notes: list[NoteEvent]) -> list[NoteEvent]:
    """drop duplicate notes that appear in overlapping chunk edges."""
    ordered = sorted(notes, key=lambda note: (note.start, note.pitch_midi, -note.amplitude))
    merged: list[NoteEvent] = []
    for note in ordered:
        duplicate = next(
            (
                existing
                for existing in merged
                if existing.pitch_midi == note.pitch_midi
                and abs(existing.start - note.start) <= NOTE_MERGE_SECONDS
            ),
            None,
        )
        if duplicate is None:
            merged.append(note)
            continue
        if note.amplitude > duplicate.amplitude or note.end > duplicate.end:
            merged[merged.index(duplicate)] = NoteEvent(
                start=min(duplicate.start, note.start),
                end=max(duplicate.end, note.end),
                pitch_midi=note.pitch_midi,
                amplitude=max(duplicate.amplitude, note.amplitude),
            )
    return sorted(merged, key=lambda note: (note.start, note.pitch_midi))


def transcribe_notes_chunked(
    wav_path: Path,
    notes_model: NoteTranscriber,
    *,
    chunk_seconds: float = 20.0,
    overlap_seconds: float = 0.5,
) -> list[NoteEvent]:
    info = sf.info(str(wav_path))
    duration = float(info.duration)
    if duration <= chunk_seconds:
        return notes_model.transcribe_notes(wav_path).notes

    hop = max(chunk_seconds - overlap_seconds, 1.0)
    notes: list[NoteEvent] = []
    start = 0.0
    with tempfile.TemporaryDirectory(prefix="nofret-audio-chunk-") as tmp:
        while start < duration:
            stop = min(start + chunk_seconds, duration)
            audio, sample_rate = sf.read(
                str(wav_path),
                start=int(start * info.samplerate),
                stop=int(stop * info.samplerate),
                dtype="float32",
                always_2d=True,
            )
            chunk_path = Path(tmp) / f"chunk-{start:.3f}.wav"
            sf.write(chunk_path, audio, sample_rate)
            for note in notes_model.transcribe_notes(chunk_path).notes:
                notes.append(
                    NoteEvent(
                        start=round(note.start + start, 4),
                        end=round(note.end + start, 4),
                        pitch_midi=note.pitch_midi,
                        amplitude=note.amplitude,
                    )
                )
            if stop >= duration:
                break
            start += hop
    return merge_notes(notes)


def detect_onsets(y: NDArray[np.float32], sample_rate: int) -> list[float]:
    import librosa

    frames = librosa.onset.onset_detect(y=y, sr=sample_rate, units="time")
    return [round(float(value), 3) for value in frames]


def analyze_audio(
    wav_path: Path,
    notes_model: NoteTranscriber,
    sample_rate: int = 22050,
    *,
    chunk_seconds: float = 20.0,
    overlap_seconds: float = 0.5,
) -> AudioResult:
    import librosa

    notes = transcribe_notes_chunked(
        wav_path,
        notes_model,
        chunk_seconds=chunk_seconds,
        overlap_seconds=overlap_seconds,
    )
    y, loaded_sr = librosa.load(str(wav_path), sr=sample_rate, mono=True)
    sr = int(loaded_sr)
    duration = float(len(y) / sr)
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
    tempo_value = float(np.atleast_1d(tempo)[0]) if np.size(tempo) else 0.0
    beat_times = [round(float(b), 3) for b in beats]
    onset_times = detect_onsets(y, sr)

    chroma = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=CHORD_HOP)
    frame_times = librosa.frames_to_time(np.arange(chroma.shape[1]), sr=sr, hop_length=CHORD_HOP)
    if len(beat_times) >= 4:
        edges = [*beat_times[::2], duration]
    else:
        edges = [*list(np.arange(0.0, duration, 1.0)), duration]
    windows = [(float(a), float(b)) for a, b in itertools.pairwise(edges) if b > a]
    del y
    return AudioResult(
        notes=notes,
        tempo_bpm=tempo_value or None,
        beat_times=beat_times,
        chords=estimate_chords(chroma, frame_times, windows),
        duration=duration,
        onset_times=onset_times,
        patterns=detect_repeated_patterns(notes),
    )
