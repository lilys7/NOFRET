"""polyphonic note transcription with spotify basic pitch (bundled onnx model)."""

from pathlib import Path
from typing import Any

from app.ai.errors import ProviderError, ProviderUnavailableError
from app.ai.interfaces import NoteEvent, NoteTranscription

# lowest/highest sounding pitches worth keeping for guitar: ~b1 (low tunings) to ~e6
GUITAR_MIN_HZ = 60.0
GUITAR_MAX_HZ = 1400.0


class BasicPitchTranscriber:
    name = "basic_pitch"
    model = "icassp_2022/nmp.onnx"

    def __init__(
        self,
        *,
        onset_threshold: float = 0.5,
        frame_threshold: float = 0.3,
        minimum_note_length_ms: float = 80.0,
    ) -> None:
        self._onset_threshold = onset_threshold
        self._frame_threshold = frame_threshold
        self._minimum_note_length_ms = minimum_note_length_ms
        self._model: Any = None

    def load(self) -> None:
        if self._model is not None:
            return
        try:
            from basic_pitch import ICASSP_2022_MODEL_PATH
            from basic_pitch.inference import Model
        except ImportError as exc:
            raise ProviderUnavailableError(
                self.name, f"basic-pitch is not importable: {exc}"
            ) from exc
        onnx_path = Path(ICASSP_2022_MODEL_PATH).with_suffix(".onnx")
        if not onnx_path.exists():
            raise ProviderUnavailableError(self.name, f"onnx model not found at {onnx_path}")
        try:
            self._model = Model(onnx_path)
        except Exception as exc:
            raise ProviderUnavailableError(self.name, f"could not load model: {exc}") from exc

    def transcribe_notes(self, audio_path: Path) -> NoteTranscription:
        self.load()
        from basic_pitch.inference import predict

        try:
            _, _, events = predict(
                audio_path,
                self._model,
                onset_threshold=self._onset_threshold,
                frame_threshold=self._frame_threshold,
                minimum_note_length=self._minimum_note_length_ms,
                minimum_frequency=GUITAR_MIN_HZ,
                maximum_frequency=GUITAR_MAX_HZ,
                melodia_trick=True,
            )
        except Exception as exc:
            raise ProviderError(self.name, f"note transcription failed: {exc}") from exc
        notes = sorted(
            (
                NoteEvent(
                    start=round(float(start), 4),
                    end=round(float(end), 4),
                    pitch_midi=int(pitch),
                    amplitude=round(float(amplitude), 4),
                )
                for start, end, pitch, amplitude, _bends in events
            ),
            key=lambda n: (n.start, n.pitch_midi),
        )
        return NoteTranscription(provider=self.name, model=self.model, notes=notes)
