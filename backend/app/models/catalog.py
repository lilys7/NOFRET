"""artists, songs, and youtube tutorial metadata. no youtube media is stored."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, utcnow


class Artist(TimestampMixin, Base):
    __tablename__ = "artists"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), unique=True, index=True)

    songs = relationship("Song", back_populates="artist")


class Song(TimestampMixin, Base):
    __tablename__ = "songs"
    __table_args__ = (UniqueConstraint("title", "artist_id", name="uq_songs_title_artist"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(300), index=True)
    artist_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("artists.id", ondelete="SET NULL"), index=True, nullable=True
    )

    artist = relationship("Artist", back_populates="songs")
    tutorials = relationship("Tutorial", back_populates="song")


class Tutorial(TimestampMixin, Base):
    __tablename__ = "tutorials"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    youtube_video_id: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    song_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("songs.id", ondelete="SET NULL"), index=True, nullable=True
    )
    title: Mapped[str] = mapped_column(String(300))
    channel_id: Mapped[str] = mapped_column(String(64), index=True)
    channel_title: Mapped[str] = mapped_column(String(200), index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    embeddable: Mapped[bool] = mapped_column(Boolean, default=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    song = relationship("Song", back_populates="tutorials")
