"""application settings loaded from environment variables and the repo-level .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"),
        extra="ignore",
        env_ignore_empty=True,
    )

    app_env: Literal["development", "test", "production"] = "development"

    # speech transcription
    speech_provider: Literal["faster_whisper", "openai"] = "faster_whisper"
    whisper_model: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_download_root: Path | None = None
    whisper_allow_download: bool = True

    # structured extraction llm
    llm_provider: Literal["ollama", "openai", "none"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b-instruct"
    ollama_timeout_seconds: float = 180.0
    ollama_num_ctx: int = 8192
    ollama_num_predict: int = 2048
    llm_max_retries: int = 1
    llm_chunk_max_chars: int = 2500
    llm_prefilter: bool = True

    # audio note transcription
    note_provider: Literal["basic_pitch"] = "basic_pitch"
    audio_sample_rate: int = 22050

    # vision object detection (local onnx weights only by default)
    vision_provider: Literal["onnx_yolo", "none"] = "onnx_yolo"
    vision_model_path: Path | None = None
    vision_class_names: str = "dot,finger,fret,fretboard"
    vision_input_size: int = 640
    vision_confidence_threshold: float = 0.4
    vision_frame_interval_seconds: float = 2.0
    vision_max_frames_per_analysis: int = 600

    # optional cloud provider; never used unless explicitly selected above
    openai_api_key: SecretStr | None = None
    openai_transcription_model: str = "whisper-1"
    openai_extraction_model: str = "gpt-4o-2024-08-06"

    # limits
    max_media_duration_seconds: int = 2400


@lru_cache
def get_settings() -> Settings:
    return Settings()
