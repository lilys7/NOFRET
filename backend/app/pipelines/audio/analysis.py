"""audio pipeline: note events (basic pitch) plus tempo, beats and chord estimates (librosa)."""

import itertools
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from app.ai.interfaces import NoteEvent, NoteTranscriber
from app.music.pitch import pc_name
from app.pipelines.ir import ChordEstimate

CHORD_HOP = 4096
MIN_CHORD_SIMILARITY = 0.6


@dataclass
class AudioResult:
    notes: list[NoteEvent]
    tempo_bpm: float | None
    beat_times: list[float]
    chords: list[ChordEstimate]
    duration: float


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


def analyze_audio(
    wav_path: Path, notes_model: NoteTranscriber, sample_rate: int = 22050
) -> AudioResult:
    import librosa

    notes = notes_model.transcribe_notes(wav_path).notes
    y, sr = librosa.load(str(wav_path), sr=sample_rate, mono=True)
    duration = float(len(y) / sr)
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
    tempo_value = float(np.atleast_1d(tempo)[0]) if np.size(tempo) else 0.0
    beat_times = [round(float(b), 3) for b in beats]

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
    )
