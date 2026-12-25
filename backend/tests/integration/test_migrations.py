"""alembic upgrade and downgrade against the compose database."""

import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

BACKEND = Path(__file__).resolve().parents[2]


def _alembic(*args: str) -> None:
    subprocess.run(["uv", "run", "alembic", *args], cwd=BACKEND, check=True)


def test_migrations_upgrade_and_downgrade() -> None:
    _alembic("upgrade", "head")
    _alembic("downgrade", "0001_initial")
    _alembic("upgrade", "head")
