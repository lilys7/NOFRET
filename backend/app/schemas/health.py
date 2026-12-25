"""health response schemas."""

from typing import Literal

from pydantic import BaseModel


class LiveResponse(BaseModel):
    status: Literal["ok"]
    service: str


class CheckResult(BaseModel):
    status: Literal["ok", "error"]
    detail: str | None = None


class ReadyResponse(BaseModel):
    status: Literal["ok", "error"]
    checks: dict[str, CheckResult]
