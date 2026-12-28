"""provider selection and local provider behaviour, all without api keys or network."""

import json
from pathlib import Path

import httpx
import numpy as np
import pytest

from app.ai import registry
from app.ai.errors import ProviderError, ProviderOutputError, ProviderUnavailableError
from app.ai.providers.faster_whisper_transcriber import FasterWhisperTranscriber
from app.ai.providers.ollama_llm import OllamaLLM
from app.ai.providers.onnx_yolo_detector import decode_yolo_output, letterbox
from tests.conftest import make_settings


class TestRegistry:
    def test_defaults_are_local(self) -> None:
        s = make_settings()
        assert s.speech_provider == "faster_whisper"
        assert s.llm_provider == "ollama"
        assert s.note_provider == "basic_pitch"
        assert s.openai_api_key is None
        assert isinstance(registry.get_transcriber(s), FasterWhisperTranscriber)

    def test_openai_without_key_is_unavailable_not_silent(self) -> None:
        s = make_settings(speech_provider="openai", llm_provider="openai")
        with pytest.raises(ProviderUnavailableError, match="OPENAI_API_KEY"):
            registry.get_transcriber(s)
        with pytest.raises(ProviderUnavailableError, match="OPENAI_API_KEY"):
            registry.get_llm(s)

    def test_missing_ollama_does_not_fall_back(self) -> None:
        # nothing listens on this port; must raise instead of choosing another provider
        s = make_settings(ollama_base_url="http://127.0.0.1:9", openai_api_key="sk-test")
        with pytest.raises(ProviderUnavailableError, match="ollama serve"):
            registry.get_llm(s)

    def test_llm_disabled(self) -> None:
        assert registry.get_llm(make_settings(llm_provider="none")) is None

    def test_vision_without_local_model_is_unavailable(self) -> None:
        with pytest.raises(ProviderUnavailableError, match="VISION_MODEL_PATH"):
            registry.get_detector(make_settings())
        assert registry.get_detector(make_settings(vision_provider="none")) is None

    def test_missing_local_model_does_not_select_roboflow(self) -> None:
        settings = make_settings(roboflow_api_key="rf-test")
        with pytest.raises(ProviderUnavailableError, match="VISION_MODEL_PATH"):
            registry.get_detector(settings)

    def test_roboflow_without_key_is_unavailable(self) -> None:
        with pytest.raises(ProviderUnavailableError, match="ROBOFLOW_API_KEY"):
            registry.get_detector(make_settings(vision_provider="roboflow"))

    def test_whisper_missing_model_offline(self, tmp_path: Path) -> None:
        t = FasterWhisperTranscriber("tiny.en", download_root=tmp_path, allow_download=False)
        with pytest.raises(ProviderUnavailableError, match="nofret models pull"):
            t.load()


def _ollama(handler) -> OllamaLLM:  # type: ignore[no-untyped-def]
    return OllamaLLM(
        "qwen2.5:7b-instruct", client=httpx.Client(transport=httpx.MockTransport(handler))
    )


class TestOllama:
    def test_check_available_model_missing(self) -> None:
        llm = _ollama(lambda r: httpx.Response(200, json={"models": [{"name": "llama3:latest"}]}))
        with pytest.raises(ProviderUnavailableError, match=r"ollama pull qwen2\.5:7b-instruct"):
            llm.check_available()

    def test_check_available_ok(self) -> None:
        llm = _ollama(
            lambda r: httpx.Response(200, json={"models": [{"name": "qwen2.5:7b-instruct"}]})
        )
        llm.check_available()

    def test_complete_json_sends_schema_and_returns_content(self) -> None:
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen.update(json.loads(request.content))
            return httpx.Response(200, json={"message": {"content": '{"instructions": []}'}})

        out = _ollama(handler).complete_json(system="s", prompt="p", json_schema={"type": "object"})
        assert out == '{"instructions": []}'
        assert seen["format"] == {"type": "object"}
        assert seen["stream"] is False and seen["options"]["temperature"] == 0

    def test_model_not_found(self) -> None:
        llm = _ollama(lambda r: httpx.Response(404, json={"error": "model not found"}))
        with pytest.raises(ProviderUnavailableError):
            llm.complete_json(system="s", prompt="p", json_schema={})

    def test_timeout_is_not_reported_as_unreachable(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("slow", request=request)

        with pytest.raises(ProviderError, match="timed out") as info:
            _ollama(handler).complete_json(system="s", prompt="p", json_schema={})
        assert not isinstance(info.value, ProviderUnavailableError)

    def test_truncated_generation_is_an_output_error(self) -> None:
        llm = _ollama(
            lambda r: httpx.Response(
                200, json={"message": {"content": '{"instr'}, "done_reason": "length"}
            )
        )
        with pytest.raises(ProviderOutputError, match="token limit"):
            llm.complete_json(system="s", prompt="p", json_schema={})

    def test_server_error(self) -> None:
        llm = _ollama(lambda r: httpx.Response(500, text="boom"))
        with pytest.raises(ProviderError):
            llm.complete_json(system="s", prompt="p", json_schema={})


class TestYoloDecode:
    def test_letterbox_and_decode_round_trip(self) -> None:
        image = np.zeros((360, 640, 3), dtype=np.uint8)
        _, scale, pad = letterbox(image, 640)
        assert scale == 1.0 and pad == (0, 140)
        classes = ["dot", "finger", "fret", "fretboard"]
        out = np.zeros((1, 4 + len(classes), 3), dtype=np.float32)
        # box 0: fretboard at source (100, 50)-(300, 150) -> network coords shifted by pad
        out[0, :4, 0] = [200, 100 + 140, 200, 100]
        out[0, 4 + 3, 0] = 0.9
        # box 1: duplicate with lower score -> removed by nms
        out[0, :4, 1] = [202, 100 + 140, 200, 100]
        out[0, 4 + 3, 1] = 0.8
        # box 2: below threshold
        out[0, :4, 2] = [50, 200, 10, 10]
        out[0, 4 + 1, 2] = 0.1
        dets = decode_yolo_output(out, classes, scale=scale, pad=pad, conf_threshold=0.4)
        assert len(dets) == 1
        d = dets[0]
        assert d.class_name == "fretboard" and d.confidence == pytest.approx(0.9)
        assert d.bbox == pytest.approx((100, 50, 300, 150))

    def test_class_count_mismatch(self) -> None:
        with pytest.raises(ValueError, match="classes"):
            decode_yolo_output(
                np.zeros((1, 6, 1), dtype=np.float32),
                ["a"],
                scale=1,
                pad=(0, 0),
                conf_threshold=0.5,
            )
