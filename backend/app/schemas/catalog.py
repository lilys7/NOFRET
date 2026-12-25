"""search, song, and tutorial schemas."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class TutorialResponse(BaseModel):
    id: UUID
    youtube_video_id: str
    song_id: UUID | None
    title: str
    channel_id: str
    channel_title: str
    description: str | None
    thumbnail_url: str | None
    duration_seconds: int | None
    embeddable: bool
    published_at: datetime | None
    embed_url: str | None


class SongResponse(BaseModel):
    id: UUID
    title: str
    artist_name: str | None
    tutorials: list[TutorialResponse] = Field(default_factory=list)


class SearchResponse(BaseModel):
    query: str
    kind: Literal["song", "artist", "creator"]
    items: list[TutorialResponse]
    next_page_token: str | None
    prev_page_token: str | None


class SongSearchResponse(BaseModel):
    query: str
    items: list[SongResponse]
    next_page_token: str | None
