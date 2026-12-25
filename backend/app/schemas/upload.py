"""upload request and response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl


class UploadCreateRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=120)
    size_bytes: int = Field(gt=0)
    rights_attested: bool
    tutorial_id: UUID | None = None
    source_url: HttpUrl | None = None


class PresignedPost(BaseModel):
    url: str
    fields: dict[str, str]


class UploadCreateResponse(BaseModel):
    id: UUID
    status: str
    upload: PresignedPost
    expires_in: int


class UploadResponse(BaseModel):
    id: UUID
    tutorial_id: UUID | None
    original_filename: str
    content_type: str
    size_bytes: int
    duration_seconds: float | None
    status: str
    rights_attested: bool
    rejection_reason: str | None
    created_at: datetime


class UploadListResponse(BaseModel):
    items: list[UploadResponse]
