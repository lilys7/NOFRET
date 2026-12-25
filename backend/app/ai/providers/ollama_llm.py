"""local llm via the ollama http api, using schema-constrained json output."""

from typing import Any

import httpx

from app.ai.errors import ProviderError, ProviderOutputError, ProviderUnavailableError


def _with_tag(model: str) -> str:
    return model if ":" in model else f"{model}:latest"


class OllamaLLM:
    name = "ollama"

    def __init__(
        self,
        model: str,
        *,
        base_url: str = "http://localhost:11434",
        timeout_seconds: float = 180.0,
        num_ctx: int = 8192,
        num_predict: int = 2048,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        # num_ctx: ollama's default context is small enough that prompt + schema overflow it.
        # num_predict: caps runaway generations, which small models produce on long inputs.
        self._num_ctx = num_ctx
        self._num_predict = num_predict
        self._client = client or httpx.Client(timeout=timeout_seconds)

    def check_available(self) -> None:
        """raise ProviderUnavailableError unless the server is up and the model is pulled."""
        try:
            response = self._client.get(f"{self._base_url}/api/tags")
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                self.name,
                f"ollama is not reachable at {self._base_url} ({exc}). "
                "start it with `ollama serve`",
            ) from exc
        installed = {m.get("name") for m in response.json().get("models", [])}
        if _with_tag(self.model) not in installed:
            raise ProviderUnavailableError(
                self.name, f"model '{self.model}' is not pulled. run `ollama pull {self.model}`"
            )

    def complete_json(self, *, system: str, prompt: str, json_schema: dict[str, Any]) -> str:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "format": json_schema,
            "stream": False,
            "options": {
                "temperature": 0,
                "num_ctx": self._num_ctx,
                "num_predict": self._num_predict,
            },
        }
        try:
            response = self._client.post(
                f"{self._base_url}/api/chat", json=payload, timeout=self._timeout
            )
        except httpx.TimeoutException as exc:
            raise ProviderError(
                self.name, f"generation timed out after {self._timeout:.0f}s ({self.model})"
            ) from exc
        except httpx.TransportError as exc:
            raise ProviderUnavailableError(
                self.name,
                f"ollama is not reachable at {self._base_url} ({exc}). "
                "start it with `ollama serve`",
            ) from exc
        if response.status_code == 404:
            raise ProviderUnavailableError(
                self.name, f"model '{self.model}' is not pulled. run `ollama pull {self.model}`"
            )
        if response.status_code >= 400:
            raise ProviderError(self.name, f"http {response.status_code}: {response.text[:500]}")
        data = response.json()
        content = data.get("message", {}).get("content")
        if not isinstance(content, str):
            raise ProviderError(self.name, "response did not contain message content")
        if data.get("done_reason") == "length":
            raise ProviderOutputError(
                self.name, f"output hit the {self._num_predict}-token limit and was cut off"
            )
        return content
