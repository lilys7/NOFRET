"""object-storage health probe. uploads arrive in a later phase."""

import httpx

from app.core.config import Settings, get_settings


async def check_storage(settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    if not cfg.s3_endpoint_url:
        raise RuntimeError("s3 endpoint is not configured")
    url = cfg.s3_endpoint_url.rstrip("/") + "/minio/health/live"
    async with httpx.AsyncClient(timeout=3.0) as client:
        response = await client.get(url)
        response.raise_for_status()
