"""celery tasks. analysis orchestration is added after the foundation is in place."""

from app.workers.celery_app import celery_app


@celery_app.task(name="nofret.ping")  # type: ignore[untyped-decorator]
def ping() -> str:
    return "pong"
