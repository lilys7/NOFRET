"""liveness and readiness endpoints."""

from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Response

from app.cache.redis import check_redis
from app.core.config import get_settings
from app.db.session import check_database
from app.integrations.storage import check_storage
from app.schemas.health import CheckResult, LiveResponse, ReadyResponse

router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=LiveResponse)
async def live() -> LiveResponse:
    return LiveResponse(status="ok", service=get_settings().app_name)


async def _run_check(probe: Callable[[], Awaitable[None]]) -> CheckResult:
    try:
        await probe()
    except Exception as exc:
        return CheckResult(status="error", detail=type(exc).__name__)
    return CheckResult(status="ok")


@router.get("/health/ready", response_model=ReadyResponse)
async def ready(response: Response) -> ReadyResponse:
    checks = {
        "database": await _run_check(check_database),
        "redis": await _run_check(check_redis),
        "storage": await _run_check(check_storage),
    }
    ok = all(item.status == "ok" for item in checks.values())
    if not ok:
        response.status_code = 503
    return ReadyResponse(status="ok" if ok else "error", checks=checks)
