"""redis client used by health checks and, later, rate limits and celery."""

from redis.asyncio import Redis

from app.core.config import Settings, get_settings

_client: Redis | None = None


def get_redis(settings: Settings | None = None) -> Redis:
    global _client
    if _client is None:
        cfg = settings or get_settings()
        _client = Redis.from_url(cfg.redis_url, decode_responses=True)
    return _client


async def check_redis(settings: Settings | None = None) -> None:
    client = get_redis(settings)
    pong = await client.ping()
    if pong is not True:
        raise RuntimeError("redis ping failed")


async def close_redis() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
    _client = None
