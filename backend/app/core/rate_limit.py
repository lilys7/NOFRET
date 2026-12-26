"""redis-backed request limits."""

from fastapi import HTTPException, Request, status

from app.cache.redis import redis_client
from app.core.config import get_settings


def client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def enforce_auth_rate_limit(request: Request) -> None:
    settings = get_settings()
    limit = settings.rate_limit_auth_per_minute
    key = f"ratelimit:auth:{client_ip(request)}"
    try:
        async with redis_client() as redis:
            count = await redis.incr(key)
            if count == 1:
                await redis.expire(key, 60)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="rate limiter unavailable",
        ) from exc
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="too many auth attempts, try again in a minute",
        )


async def enforce_search_rate_limit(request: Request) -> None:
    settings = get_settings()
    limit = settings.rate_limit_search_per_minute
    key = f"ratelimit:search:{client_ip(request)}"
    try:
        async with redis_client() as redis:
            count = await redis.incr(key)
            if count == 1:
                await redis.expire(key, 60)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="rate limiter unavailable",
        ) from exc
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="too many searches, try again in a minute",
        )


async def enforce_analysis_rate_limit(user_id: str) -> None:
    settings = get_settings()
    limit = settings.rate_limit_analyses_per_hour
    key = f"ratelimit:analyses:{user_id}"
    try:
        async with redis_client() as redis:
            count = await redis.incr(key)
            if count == 1:
                await redis.expire(key, 3600)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="rate limiter unavailable",
        ) from exc
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="too many analyses, try again later",
        )
