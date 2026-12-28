"""builds providers from settings.

each factory constructs exactly the provider that is configured. there is no automatic
fallback: if the selected local model is missing, a ProviderUnavailableError is raised so the
caller can report it, instead of silently routing work to a paid api.
"""

from app.ai.interfaces import JsonLLM, NoteTranscriber, ObjectDetector, SpeechTranscriber
from app.core.config import Settings


def _openai_key(settings: Settings) -> str | None:
    return settings.openai_api_key.get_secret_value() if settings.openai_api_key else None


def get_transcriber(settings: Settings) -> SpeechTranscriber:
    if settings.speech_provider == "openai":
        from app.ai.providers.openai_providers import OpenAITranscriber

        return OpenAITranscriber(_openai_key(settings), settings.openai_transcription_model)
    from app.ai.providers.faster_whisper_transcriber import FasterWhisperTranscriber

    return FasterWhisperTranscriber(
        settings.whisper_model,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
        download_root=settings.whisper_download_root,
        allow_download=settings.whisper_allow_download,
    )


def get_llm(settings: Settings) -> JsonLLM | None:
    """returns None when llm extraction is disabled (rule-based extraction still runs)."""
    if settings.llm_provider == "none":
        return None
    if settings.llm_provider == "openai":
        from app.ai.providers.openai_providers import OpenAILLM

        return OpenAILLM(_openai_key(settings), settings.openai_extraction_model)
    from app.ai.providers.ollama_llm import OllamaLLM

    llm = OllamaLLM(
        settings.ollama_model,
        base_url=settings.ollama_base_url,
        timeout_seconds=settings.ollama_timeout_seconds,
        num_ctx=settings.ollama_num_ctx,
        num_predict=settings.ollama_num_predict,
    )
    llm.check_available()
    return llm


def get_note_transcriber(settings: Settings) -> NoteTranscriber:
    from app.ai.providers.basic_pitch_notes import BasicPitchTranscriber

    return BasicPitchTranscriber()


def get_detector(settings: Settings) -> ObjectDetector | None:
    """returns None when vision is disabled; raises if the selected provider cannot run.

    a missing local onnx file never selects the hosted roboflow provider.
    """
    if settings.vision_provider == "none":
        return None
    if settings.vision_provider == "roboflow":
        from app.ai.providers.roboflow_detector import RoboflowDetector

        key = settings.roboflow_api_key.get_secret_value() if settings.roboflow_api_key else None
        return RoboflowDetector(
            key,
            settings.roboflow_model_id,
            api_url=settings.roboflow_api_url,
            conf_threshold=settings.vision_confidence_threshold,
            timeout_seconds=settings.roboflow_timeout_seconds,
        )
    from app.ai.providers.onnx_yolo_detector import OnnxYoloDetector

    names = [n.strip() for n in settings.vision_class_names.split(",") if n.strip()]
    return OnnxYoloDetector(
        settings.vision_model_path,
        names,
        input_size=settings.vision_input_size,
        conf_threshold=settings.vision_confidence_threshold,
    )
