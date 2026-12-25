"""auth, session, library ownership, and account deletion against compose services."""

from uuid import uuid4

import pytest
import redis
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def clear_auth_rate_limit() -> None:
    client = redis.Redis.from_url(get_settings().redis_url, decode_responses=True)
    keys = list(client.scan_iter("ratelimit:auth:*"))
    if keys:
        client.delete(*keys)
    client.close()


def _client() -> TestClient:
    return TestClient(create_app())


def _csrf(client: TestClient) -> dict[str, str]:
    response = client.get("/auth/csrf")
    assert response.status_code == 200, response.text
    token = response.json()["csrf_token"]
    return {"X-CSRF-Token": token}


def _email() -> str:
    return f"user-{uuid4().hex}@example.com"


def test_register_login_logout_and_me() -> None:
    client = _client()
    headers = _csrf(client)
    email = _email()

    created = client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD, "display_name": "Lily"},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    assert created.json()["email"] == email
    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["display_name"] == "Lily"

    logged_out = client.post("/auth/logout", headers=_csrf(client))
    assert logged_out.status_code == 200
    assert client.get("/auth/me").status_code == 401

    logged_in = client.post(
        "/auth/login",
        json={"email": email, "password": PASSWORD},
        headers=_csrf(client),
    )
    assert logged_in.status_code == 200, logged_in.text
    assert client.get("/auth/me").json()["email"] == email


def test_login_rejects_wrong_password() -> None:
    client = _client()
    email = _email()
    client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD},
        headers=_csrf(client),
    )
    client.post("/auth/logout", headers=_csrf(client))
    failed = client.post(
        "/auth/login",
        json={"email": email, "password": "wrong-password-1"},
        headers=_csrf(client),
    )
    assert failed.status_code == 401


def test_mutating_auth_requires_csrf() -> None:
    client = _client()
    response = client.post(
        "/auth/register",
        json={"email": _email(), "password": PASSWORD},
    )
    assert response.status_code == 403


def test_library_is_private_to_the_owner() -> None:
    owner = _client()
    other = _client()
    owner_email = _email()
    other_email = _email()

    owner.post(
        "/auth/register",
        json={"email": owner_email, "password": PASSWORD},
        headers=_csrf(owner),
    )
    other.post(
        "/auth/register",
        json={"email": other_email, "password": PASSWORD},
        headers=_csrf(other),
    )

    created = owner.post(
        "/users/me/library",
        json={"title": "Blackbird practice", "notes": "capo 2"},
        headers=_csrf(owner),
    )
    assert created.status_code == 200, created.text
    item_id = created.json()["id"]

    listed = owner.get("/users/me/library")
    assert listed.status_code == 200
    assert listed.json()["items"][0]["id"] == item_id

    other_list = other.get("/users/me/library")
    assert other_list.status_code == 200
    assert other_list.json()["items"] == []

    stolen = other.delete(f"/users/me/library/{item_id}", headers=_csrf(other))
    assert stolen.status_code == 404
    still_there = owner.get("/users/me/library")
    assert still_there.json()["items"][0]["id"] == item_id


def test_account_deletion_revokes_access() -> None:
    client = _client()
    email = _email()
    client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD},
        headers=_csrf(client),
    )
    deleted = client.request(
        "DELETE",
        "/auth/me",
        json={"password": PASSWORD},
        headers=_csrf(client),
    )
    assert deleted.status_code == 200, deleted.text
    assert client.get("/auth/me").status_code == 401
    again = client.post(
        "/auth/login",
        json={"email": email, "password": PASSWORD},
        headers=_csrf(client),
    )
    assert again.status_code == 401


def test_auth_rate_limit() -> None:
    client = _client()
    limit = get_settings().rate_limit_auth_per_minute
    last_status = 0
    for _ in range(limit + 1):
        response = client.post(
            "/auth/login",
            json={"email": "nobody@example.com", "password": PASSWORD},
            headers=_csrf(client),
        )
        last_status = response.status_code
    assert last_status == 429
