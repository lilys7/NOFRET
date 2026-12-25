"""provider protocols and the plain data types they return."""

from pathlib import Path
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, Field


class TranscriptWord(BaseModel):
    start: float
    end: float
    text: str
    probability: float | None = None


class TranscriptSegment(BaseModel):
    id: int
    start: float
    end: float
    text: str
    avg_logprob: float | None = None
    no_speech_prob: float | None = None
    words: list[TranscriptWord] = Field(default_factory=list)


class Transcript(BaseModel):
    provider: str
    model: str
    language: str | None
    duration: float | None
    segments: list[TranscriptSegment]


class NoteEvent(BaseModel):
    start: float
    end: float
    pitch_midi: int
    amplitude: float


class NoteTranscription(BaseModel):
    provider: str
    model: str
    notes: list[NoteEvent]


class Detection(BaseModel):
    class_name: str
    confidence: float
    # pixel coordinates in the source frame: x1, y1, x2, y2
    bbox: tuple[float, float, float, float]


class SpeechTranscriber(Protocol):
    name: str
    model: str

    def transcribe(self, audio_path: Path) -> Transcript: ...


class JsonLLM(Protocol):
    """returns raw json text constrained by a json schema. validation happens in structured.py."""

    name: str
    model: str

    def complete_json(self, *, system: str, prompt: str, json_schema: dict[str, Any]) -> str: ...


class NoteTranscriber(Protocol):
    name: str
    model: str

    def transcribe_notes(self, audio_path: Path) -> NoteTranscription: ...


class ObjectDetector(Protocol):
    name: str
    model: str

    def detect(self, image_bgr: NDArray[np.uint8]) -> list[Detection]: ...
