"""artists, songs, tutorials, and media assets

Revision ID: 0003_discovery
Revises: 0002_accounts
Create Date: 2026-12-25

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_discovery"
down_revision: str | None = "0002_accounts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "artists",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_artists_name", "artists", ["name"], unique=True)

    op.create_table(
        "songs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("artist_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["artist_id"], ["artists.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("title", "artist_id", name="uq_songs_title_artist"),
    )
    op.create_index("ix_songs_title", "songs", ["title"], unique=False)
    op.create_index("ix_songs_artist_id", "songs", ["artist_id"], unique=False)

    op.create_table(
        "tutorials",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("youtube_video_id", sa.String(length=16), nullable=False),
        sa.Column("song_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("channel_id", sa.String(length=64), nullable=False),
        sa.Column("channel_title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("thumbnail_url", sa.String(length=500), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("embeddable", sa.Boolean(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["song_id"], ["songs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tutorials_youtube_video_id", "tutorials", ["youtube_video_id"], unique=True)
    op.create_index("ix_tutorials_song_id", "tutorials", ["song_id"], unique=False)
    op.create_index("ix_tutorials_channel_id", "tutorials", ["channel_id"], unique=False)
    op.create_index("ix_tutorials_channel_title", "tutorials", ["channel_title"], unique=False)

    op.create_table(
        "media_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("tutorial_id", sa.Uuid(), nullable=True),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("rights_attested", sa.Boolean(), nullable=False),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("retention_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tutorial_id"], ["tutorials.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key"),
    )
    op.create_index("ix_media_assets_owner_id", "media_assets", ["owner_id"], unique=False)
    op.create_index("ix_media_assets_tutorial_id", "media_assets", ["tutorial_id"], unique=False)
    op.create_index("ix_media_assets_status", "media_assets", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_media_assets_status", table_name="media_assets")
    op.drop_index("ix_media_assets_tutorial_id", table_name="media_assets")
    op.drop_index("ix_media_assets_owner_id", table_name="media_assets")
    op.drop_table("media_assets")
    op.drop_index("ix_tutorials_channel_title", table_name="tutorials")
    op.drop_index("ix_tutorials_channel_id", table_name="tutorials")
    op.drop_index("ix_tutorials_song_id", table_name="tutorials")
    op.drop_index("ix_tutorials_youtube_video_id", table_name="tutorials")
    op.drop_table("tutorials")
    op.drop_index("ix_songs_artist_id", table_name="songs")
    op.drop_index("ix_songs_title", table_name="songs")
    op.drop_table("songs")
    op.drop_index("ix_artists_name", table_name="artists")
    op.drop_table("artists")
