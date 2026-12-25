"""health endpoint and celery ping tests that need no running services."""

from fastapi.testclient import TestClient

from app.main import create_app
from app.workers.celery_app import celery_app
from app.workers.tasks import ping


def test_live_returns_ok() -> None:
    client = TestClient(create_app())
    response = client.get("/health/live")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "NOFRET"
    assert response.headers["x-request-id"]


def test_ready_reports_unavailable_services(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def fail() -> None:
        raise ConnectionError("down")

    monkeypatch.setattr("app.api.routes.health.check_database", fail)
    monkeypatch.setattr("app.api.routes.health.check_redis", fail)
    monkeypatch.setattr("app.api.routes.health.check_storage", fail)
    client = TestClient(create_app())
    response = client.get("/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "error"
    assert body["checks"]["database"]["status"] == "error"
    assert body["checks"]["redis"]["status"] == "error"
    assert body["checks"]["storage"]["status"] == "error"


def test_celery_ping_runs_eagerly() -> None:
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True
    try:
        assert ping.delay().get(timeout=1) == "pong"
    finally:
        celery_app.conf.task_always_eager = False
