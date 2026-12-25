"""library request and response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class LibraryItemCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)


class LibraryItemResponse(BaseModel):
    id: UUID
    title: str
    notes: str | None
    created_at: datetime
    updated_at: datetime


class LibraryListResponse(BaseModel):
    items: list[LibraryItemResponse]
