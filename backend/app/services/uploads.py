"""authorized uploads: presign, then validate the stored object."""

import tempfile
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.base import utcnow
from app.integrations import storage
from app.media.validate import ALLOWED_SUFFIXES, UploadValidationError, validate_media_file
from app.models import MediaAsset, Tutorial, User
from app.schemas.upload import (
    PresignedPost,
    UploadCreateRequest,
    UploadCreateResponse,
    UploadResponse,
)


def upload_response(asset: MediaAsset) -> UploadResponse:
    return UploadResponse(
        id=asset.id,
        tutorial_id=asset.tutorial_id,
        original_filename=asset.original_filename,
        content_type=asset.content_type,
        size_bytes=asset.size_bytes,
        duration_seconds=asset.duration_seconds,
        status=asset.status,
        rights_attested=asset.rights_attested,
        rejection_reason=asset.rejection_reason,
        created_at=asset.created_at,
    )


def _reject_unsupported_source(payload: UploadCreateRequest) -> None:
    if payload.source_url is not None:
        host = str(payload.source_url.host or "").lower()
        if "youtube.com" in host or "youtu.be" in host:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="youtube videos cannot be analyzed; upload a recording you have rights to",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="unsupported media source; upload a local recording you have rights to",
        )
    suffix = Path(payload.filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="unsupported media source or file type",
        )


async def create_upload(
    db: AsyncSession, owner: User, payload: UploadCreateRequest
) -> UploadCreateResponse:
    settings = get_settings()
    if not payload.rights_attested:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="rights attestation is required before upload",
        )
    _reject_unsupported_source(payload)
    if payload.size_bytes > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="uploaded file is larger than the allowed size",
        )
    if payload.tutorial_id is not None:
        tutorial = await db.get(Tutorial, payload.tutorial_id)
        if tutorial is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="tutorial not found")
    asset_id = uuid4()
    suffix = Path(payload.filename).suffix.lower()
    storage_key = f"uploads/{owner.id}/{asset_id}{suffix}"
    asset = MediaAsset(
        id=asset_id,
        owner_id=owner.id,
        tutorial_id=payload.tutorial_id,
        storage_key=storage_key,
        original_filename=payload.filename,
        content_type=payload.content_type,
        size_bytes=payload.size_bytes,
        status="pending",
        rights_attested=True,
        retention_expires_at=utcnow() + timedelta(days=settings.media_retention_days),
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)
    try:
        signed = storage.create_presigned_post(
            storage_key, payload.content_type, settings.max_upload_bytes
        )
    except Exception as exc:
        asset.status = "rejected"
        asset.rejection_reason = "could not create an upload url"
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="object storage is unavailable",
        ) from exc
    return UploadCreateResponse(
        id=asset.id,
        status=asset.status,
        upload=PresignedPost(url=signed["url"], fields=signed["fields"]),
        expires_in=settings.s3_presigned_url_ttl_seconds,
    )


async def complete_upload(db: AsyncSession, owner: User, upload_id: UUID) -> UploadResponse:
    asset = await db.get(MediaAsset, upload_id)
    if asset is None or asset.owner_id != owner.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="upload not found")
    if not storage.object_exists(asset.storage_key):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="uploaded file was not found in storage",
        )
    suffix = Path(asset.original_filename).suffix.lower() or ".bin"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"upload{suffix}"
        try:
            storage.download_object(asset.storage_key, str(path))
            duration = validate_media_file(path)
        except UploadValidationError as exc:
            asset.status = "rejected"
            asset.rejection_reason = str(exc)
            await db.commit()
            await db.refresh(asset)
            return upload_response(asset)
        except Exception as exc:
            asset.status = "rejected"
            asset.rejection_reason = "could not validate uploaded media"
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="could not validate uploaded media",
            ) from exc
    asset.duration_seconds = duration
    asset.status = "ready"
    asset.rejection_reason = None
    await db.commit()
    await db.refresh(asset)
    return upload_response(asset)


async def get_upload(db: AsyncSession, owner: User, upload_id: UUID) -> UploadResponse:
    asset = await db.get(MediaAsset, upload_id)
    if asset is None or asset.owner_id != owner.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="upload not found")
    return upload_response(asset)


async def list_uploads(db: AsyncSession, owner: User) -> list[MediaAsset]:
    result = await db.execute(
        select(MediaAsset)
        .where(MediaAsset.owner_id == owner.id)
        .order_by(MediaAsset.created_at.desc())
    )
    return list(result.scalars())
