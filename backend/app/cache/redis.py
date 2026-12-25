"""redis client used by health checks and rate limits."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from redis.asyncio import Redis

from app.core.config import Settings, get_settings


@asynccontextmanager
async def redis_client(settings: Settings | None = None) -> AsyncIterator[Redis]:
    cfg = settings or get_settings()
    client = Redis.from_url(cfg.redis_url, decode_responses=True)
    try:
        yield client
    finally:
        await client.aclose()


async def check_redis(settings: Settings | None = None) -> None:
    async with redis_client(settings) as client:
        pong = await client.ping()
        if pong is not True:
            raise RuntimeError("redis ping failed")


async def close_redis() -> None:
    return None
