"""celery tasks for health checks and speech analysis."""

from uuid import UUID

from app.core.config import get_settings
from app.services.speech_job import run_speech_analysis
from app.workers.celery_app import celery_app

settings = get_settings()


@celery_app.task(name="nofret.ping")  # type: ignore[untyped-decorator]
def ping() -> str:
    return "pong"


@celery_app.task(  # type: ignore[untyped-decorator]
    name="nofret.run_speech_analysis",
    bind=True,
    soft_time_limit=settings.analysis_soft_time_limit_seconds,
    time_limit=settings.analysis_hard_time_limit_seconds,
)
def run_speech_analysis_task(_self: object, analysis_id: str) -> None:
    run_speech_analysis(UUID(analysis_id))
