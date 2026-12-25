"""optional cloud providers. only constructed when explicitly selected in settings.

the openai package is an optional extra (`uv sync --extra openai`).
"""

from pathlib import Path
from typing import Any

from app.ai.errors import ProviderError, ProviderUnavailableError
from app.ai.interfaces import Transcript, TranscriptSegment

# openai transcription upload limit
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def _client(api_key: str | None, provider: str) -> Any:
    if not api_key:
        raise ProviderUnavailableError(provider, "OPENAI_API_KEY is not set")
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise ProviderUnavailableError(
            provider, "openai package not installed. run `uv sync --extra openai`"
        ) from exc
    return OpenAI(api_key=api_key)


class OpenAITranscriber:
    name = "openai_transcription"

    def __init__(self, api_key: str | None, model: str) -> None:
        self.model = model
        self._client = _client(api_key, self.name)

    def transcribe(self, audio_path: Path) -> Transcript:
        if audio_path.stat().st_size > MAX_UPLOAD_BYTES:
            raise ProviderError(self.name, "audio exceeds the 25 mb upload limit")
        try:
            with audio_path.open("rb") as f:
                result = self._client.audio.transcriptions.create(
                    model=self.model,
                    file=f,
                    response_format="verbose_json",
                    timestamp_granularities=["segment"],
                )
        except Exception as exc:
            raise ProviderError(self.name, f"transcription failed: {exc}") from exc
        segments = [
            TranscriptSegment(id=i, start=s.start, end=s.end, text=s.text.strip())
            for i, s in enumerate(result.segments or [])
        ]
        return Transcript(
            provider=self.name,
            model=self.model,
            language=getattr(result, "language", None),
            duration=getattr(result, "duration", None),
            segments=segments,
        )


class OpenAILLM:
    name = "openai_llm"

    def __init__(self, api_key: str | None, model: str) -> None:
        self.model = model
        self._client = _client(api_key, self.name)

    def complete_json(self, *, system: str, prompt: str, json_schema: dict[str, Any]) -> str:
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                temperature=0,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "extraction", "schema": json_schema, "strict": False},
                },
            )
        except Exception as exc:
            raise ProviderError(self.name, f"completion failed: {exc}") from exc
        content = response.choices[0].message.content
        if not isinstance(content, str):
            raise ProviderError(self.name, "empty completion")
        return content
