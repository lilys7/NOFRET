"""authorized media upload endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, DbSession, require_csrf
from app.schemas.upload import (
    UploadCreateRequest,
    UploadCreateResponse,
    UploadListResponse,
    UploadResponse,
)
from app.services import uploads as upload_service

router = APIRouter(tags=["uploads"])


@router.post("/uploads", response_model=UploadCreateResponse, dependencies=[Depends(require_csrf)])
async def create_upload(
    payload: UploadCreateRequest, db: DbSession, user: CurrentUser
) -> UploadCreateResponse:
    return await upload_service.create_upload(db, user, payload)


@router.post(
    "/uploads/{upload_id}/complete",
    response_model=UploadResponse,
    dependencies=[Depends(require_csrf)],
)
async def complete_upload(upload_id: UUID, db: DbSession, user: CurrentUser) -> UploadResponse:
    return await upload_service.complete_upload(db, user, upload_id)


@router.get("/uploads/{upload_id}", response_model=UploadResponse)
async def get_upload(upload_id: UUID, db: DbSession, user: CurrentUser) -> UploadResponse:
    return await upload_service.get_upload(db, user, upload_id)


@router.get("/users/me/uploads", response_model=UploadListResponse)
async def list_uploads(db: DbSession, user: CurrentUser) -> UploadListResponse:
    items = await upload_service.list_uploads(db, user)
    return UploadListResponse(items=[upload_service.upload_response(item) for item in items])
