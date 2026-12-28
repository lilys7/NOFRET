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
    app_name: str = "NOFRET"
    log_level: str = "INFO"
    secret_key: SecretStr = SecretStr("change-me-to-a-long-random-string")
    api_base_url: str = "http://localhost:8000"
    web_base_url: str = "http://localhost:3000"
    cors_allowed_origins: str = "http://localhost:3000"

    # sessions and auth
    session_cookie_name: str = "nofret_session"
    session_ttl_hours: int = 336
    session_cookie_secure: bool = False
    csrf_cookie_name: str = "nofret_csrf"
    password_min_length: int = 10
    rate_limit_auth_per_minute: int = 10

    # postgres, redis, celery
    database_url: str = "postgresql+asyncpg://nofret:change-me@localhost:5432/nofret"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"
    celery_worker_concurrency: int = 2

    # object storage (minio locally, s3 in production)
    s3_endpoint_url: str | None = "http://localhost:9000"
    s3_region: str = "us-east-1"
    s3_access_key_id: str | None = None
    s3_secret_access_key: SecretStr | None = None
    s3_bucket_media: str = "nofret-media"
    s3_public_endpoint_url: str | None = None
    s3_presigned_url_ttl_seconds: int = 900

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
    audio_chunk_seconds: float = 20.0
    audio_chunk_overlap_seconds: float = 0.5

    # vision object detection (local onnx weights only by default)
    vision_provider: Literal["onnx_yolo", "roboflow", "none"] = "onnx_yolo"
    vision_model_path: Path | None = None
    vision_class_names: str = "dot,finger,fret,fretboard"
    vision_input_size: int = 640
    vision_confidence_threshold: float = 0.4
    vision_frame_interval_seconds: float = 2.0
    vision_max_frames_per_analysis: int = 600
    # hosted roboflow is used only when vision_provider is explicitly roboflow
    roboflow_api_key: SecretStr | None = None
    roboflow_model_id: str = "guitar_detection-cnyil/3"
    roboflow_api_url: str = "https://serverless.roboflow.com"
    roboflow_timeout_seconds: float = 30.0

    # optional cloud provider; never used unless explicitly selected above
    openai_api_key: SecretStr | None = None
    openai_transcription_model: str = "whisper-1"
    openai_extraction_model: str = "gpt-4o-2024-08-06"

    # youtube data api: discovery and metadata only
    youtube_api_key: SecretStr | None = None
    youtube_api_base_url: str = "https://www.googleapis.com/youtube/v3"

    # limits
    max_upload_bytes: int = 524288000
    max_media_duration_seconds: int = 2400
    media_retention_days: int = 30
    analysis_soft_time_limit_seconds: int = 1800
    analysis_hard_time_limit_seconds: int = 2100
    job_expiration_hours: int = 6
    user_max_analyses_per_day: int = 10
    rate_limit_search_per_minute: int = 60
    rate_limit_analyses_per_hour: int = 20


@lru_cache
def get_settings() -> Settings:
    return Settings()
