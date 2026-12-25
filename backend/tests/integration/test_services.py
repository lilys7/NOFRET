"""integration checks against compose services on localhost."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.workers.tasks import ping

pytestmark = pytest.mark.integration


def test_ready_when_services_are_up() -> None:
    client = TestClient(create_app())
    response = client.get("/health/ready")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["redis"]["status"] == "ok"
    assert body["checks"]["storage"]["status"] == "ok"


def test_celery_ping_round_trip() -> None:
    result = ping.delay()
    assert result.get(timeout=10) == "pong"
