"""object storage for health checks and user uploads."""

from typing import Any

import boto3
import httpx
from botocore.client import Config

from app.core.config import Settings, get_settings


async def check_storage(settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    if not cfg.s3_endpoint_url:
        raise RuntimeError("s3 endpoint is not configured")
    url = cfg.s3_endpoint_url.rstrip("/") + "/minio/health/live"
    async with httpx.AsyncClient(timeout=3.0) as client:
        response = await client.get(url)
        response.raise_for_status()


def _client(settings: Settings, *, public: bool = False) -> Any:
    endpoint = settings.s3_endpoint_url
    if public:
        endpoint = settings.s3_public_endpoint_url or settings.s3_endpoint_url
    secret = (
        settings.s3_secret_access_key.get_secret_value()
        if settings.s3_secret_access_key is not None
        else None
    )
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key_id,
        aws_secret_access_key=secret,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def create_presigned_post(
    storage_key: str,
    content_type: str,
    max_bytes: int,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    client = _client(cfg, public=True)
    signed = client.generate_presigned_post(
        Bucket=cfg.s3_bucket_media,
        Key=storage_key,
        Fields={"Content-Type": content_type},
        Conditions=[
            {"Content-Type": content_type},
            ["content-length-range", 1, max_bytes],
        ],
        ExpiresIn=cfg.s3_presigned_url_ttl_seconds,
    )
    return dict(signed)


def download_object(storage_key: str, destination: str, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    client = _client(cfg, public=False)
    client.download_file(cfg.s3_bucket_media, storage_key, destination)


def upload_file(
    storage_key: str, source: str, content_type: str, settings: Settings | None = None
) -> None:
    cfg = settings or get_settings()
    client = _client(cfg, public=False)
    client.upload_file(
        source,
        cfg.s3_bucket_media,
        storage_key,
        ExtraArgs={"ContentType": content_type},
    )


def object_exists(storage_key: str, settings: Settings | None = None) -> bool:
    cfg = settings or get_settings()
    client = _client(cfg, public=False)
    try:
        client.head_object(Bucket=cfg.s3_bucket_media, Key=storage_key)
    except Exception:
        return False
    return True
