"""audio note events, chord events, and analysis audio summary fields

Revision ID: 0005_audio
Revises: 0004_speech
Create Date: 2026-12-25

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005_audio"
down_revision: str | None = "0004_speech"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("analyses", sa.Column("tempo_bpm", sa.Float(), nullable=True))
    op.add_column(
        "analyses",
        sa.Column(
            "beat_times",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "analyses",
        sa.Column(
            "onset_times",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "analyses",
        sa.Column(
            "repeated_patterns",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column("analyses", sa.Column("audio_provider", sa.String(length=64), nullable=True))
    op.add_column("analyses", sa.Column("audio_model", sa.String(length=120), nullable=True))

    op.create_table(
        "audio_note_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("start_seconds", sa.Float(), nullable=False),
        sa.Column("end_seconds", sa.Float(), nullable=False),
        sa.Column("pitch_midi", sa.Integer(), nullable=False),
        sa.Column("amplitude", sa.Float(), nullable=False),
        sa.Column("model_name", sa.String(length=64), nullable=True),
        sa.Column("model_version", sa.String(length=120), nullable=True),
        sa.Column("ir_schema_version", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_audio_note_events_analysis_id", "audio_note_events", ["analysis_id"], unique=False
    )

    op.create_table(
        "chord_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("start_seconds", sa.Float(), nullable=False),
        sa.Column("end_seconds", sa.Float(), nullable=False),
        sa.Column("label", sa.String(length=16), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("model_name", sa.String(length=64), nullable=True),
        sa.Column("model_version", sa.String(length=120), nullable=True),
        sa.Column("ir_schema_version", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_chord_events_analysis_id", "chord_events", ["analysis_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_chord_events_analysis_id", table_name="chord_events")
    op.drop_table("chord_events")
    op.drop_index("ix_audio_note_events_analysis_id", table_name="audio_note_events")
    op.drop_table("audio_note_events")
    op.drop_column("analyses", "audio_model")
    op.drop_column("analyses", "audio_provider")
    op.drop_column("analyses", "repeated_patterns")
    op.drop_column("analyses", "onset_times")
    op.drop_column("analyses", "beat_times")
    op.drop_column("analyses", "tempo_bpm")
