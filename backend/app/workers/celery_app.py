"""celery application for ping and speech analysis tasks."""

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "nofret",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.tasks"],
)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_concurrency=settings.celery_worker_concurrency,
    task_track_started=True,
    broker_connection_retry_on_startup=True,
    task_default_queue="default",
    task_routes={"nofret.run_speech_analysis": {"queue": "cpu"}},
)
