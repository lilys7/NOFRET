"""local speech transcription with faster-whisper (ctranslate2)."""

from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from numpy.typing import NDArray

from app.ai.errors import ProviderError, ProviderUnavailableError
from app.ai.interfaces import Transcript, TranscriptSegment, TranscriptWord

WHISPER_SAMPLE_RATE = 16000
# biases decoding toward guitar vocabulary (e.g. "open D tuning" instead of "open detuning")
GUITAR_VOCABULARY_PROMPT = (
    "Guitar lesson. Tuning: standard, drop D, DADGAD, open D, open G, half step down. "
    "Capo on the second fret. Chords: Dsus2, Cadd9, F sharp minor, B flat. "
    "Hammer-on, pull-off, slide, fingerpicking, strumming."
)


def load_wav_16k(path: Path) -> NDArray[np.float32]:
    """read a pcm wav (already decoded by ffmpeg) as mono 16 khz float32.

    decoding here instead of inside faster-whisper avoids its pyav dependency, whose api
    changes between releases.
    """
    import soxr

    audio, sr = sf.read(str(path), dtype="float32", always_2d=True)
    mono = audio.mean(axis=1)
    if sr != WHISPER_SAMPLE_RATE:
        mono = soxr.resample(mono, sr, WHISPER_SAMPLE_RATE)
    return np.ascontiguousarray(mono, dtype=np.float32)


class FasterWhisperTranscriber:
    name = "faster_whisper"

    def __init__(
        self,
        model: str = "small",
        *,
        device: str = "cpu",
        compute_type: str = "int8",
        download_root: Path | None = None,
        allow_download: bool = True,
    ) -> None:
        self.model = model
        self._device = device
        self._compute_type = compute_type
        self._download_root = download_root
        self._allow_download = allow_download
        self._whisper: Any = None

    def load(self) -> None:
        if self._whisper is not None:
            return
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise ProviderUnavailableError(self.name, "faster-whisper is not installed") from exc
        kwargs: dict[str, Any] = {
            "device": self._device,
            "compute_type": self._compute_type,
            "download_root": str(self._download_root) if self._download_root else None,
        }
        try:
            # use the cached model without contacting hugging face; download only if missing
            self._whisper = WhisperModel(self.model, local_files_only=True, **kwargs)
            return
        except Exception as exc:
            if not self._allow_download:
                raise ProviderUnavailableError(
                    self.name,
                    f"whisper model '{self.model}' is not downloaded ({exc}). "
                    "run `uv run nofret models pull` or set WHISPER_ALLOW_DOWNLOAD=true",
                ) from exc
        try:
            self._whisper = WhisperModel(self.model, local_files_only=False, **kwargs)
        except Exception as exc:
            raise ProviderUnavailableError(
                self.name,
                f"could not load whisper model '{self.model}': {exc}. "
                "download it with `uv run nofret models pull` or set WHISPER_ALLOW_DOWNLOAD=true",
            ) from exc

    def transcribe(self, audio_path: Path) -> Transcript:
        self.load()
        try:
            audio = load_wav_16k(audio_path)
            # vad skips long guitar-only stretches, which otherwise cause hallucinated text
            raw_segments, info = self._whisper.transcribe(
                audio,
                word_timestamps=True,
                vad_filter=True,
                condition_on_previous_text=False,
                initial_prompt=GUITAR_VOCABULARY_PROMPT,
                beam_size=5,
            )
            segments = [
                TranscriptSegment(
                    id=i,
                    start=round(s.start, 3),
                    end=round(s.end, 3),
                    text=s.text.strip(),
                    avg_logprob=s.avg_logprob,
                    no_speech_prob=s.no_speech_prob,
                    words=[
                        TranscriptWord(
                            start=round(w.start, 3),
                            end=round(w.end, 3),
                            text=w.word,
                            probability=w.probability,
                        )
                        for w in (s.words or [])
                    ],
                )
                for i, s in enumerate(raw_segments)
            ]
        except Exception as exc:
            raise ProviderError(self.name, f"transcription failed: {exc}") from exc
        return Transcript(
            provider=self.name,
            model=self.model,
            language=info.language,
            duration=info.duration,
            segments=segments,
        )
