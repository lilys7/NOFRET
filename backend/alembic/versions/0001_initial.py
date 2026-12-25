"""initial schema

phase 1 records the alembic baseline. product tables arrive in phase 2.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-25

"""

from collections.abc import Sequence

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
