"""register, login, logout, profile, and account deletion."""

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import CurrentUser, DbSession, require_csrf
from app.core.config import get_settings
from app.core.rate_limit import enforce_auth_rate_limit
from app.schemas.auth import (
    CsrfResponse,
    DeleteAccountRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    UserResponse,
)
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/csrf", response_model=CsrfResponse)
async def csrf(request: Request, response: Response) -> CsrfResponse:
    token = auth_service.ensure_csrf_cookie(request, response)
    return CsrfResponse(csrf_token=token)


@router.post("/register", response_model=UserResponse, dependencies=[Depends(require_csrf)])
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: DbSession,
) -> UserResponse:
    await enforce_auth_rate_limit(request)
    user, token = await auth_service.register_user(
        db,
        request,
        email=str(payload.email),
        password=payload.password,
        display_name=payload.display_name,
    )
    auth_service.set_session_cookie(response, token)
    auth_service.ensure_csrf_cookie(request, response)
    return auth_service.user_response(user)


@router.post("/login", response_model=UserResponse, dependencies=[Depends(require_csrf)])
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
) -> UserResponse:
    await enforce_auth_rate_limit(request)
    user, token = await auth_service.login_user(
        db, request, email=str(payload.email), password=payload.password
    )
    auth_service.set_session_cookie(response, token)
    auth_service.ensure_csrf_cookie(request, response)
    return auth_service.user_response(user)


@router.post("/logout", dependencies=[Depends(require_csrf)])
async def logout(request: Request, response: Response, db: DbSession) -> dict[str, str]:
    settings = get_settings()
    await auth_service.logout_user(db, request, request.cookies.get(settings.session_cookie_name))
    auth_service.clear_session_cookie(response)
    return {"status": "ok"}


@router.get("/me", response_model=UserResponse)
async def me(user: CurrentUser) -> UserResponse:
    return auth_service.user_response(user)


@router.patch("/me", response_model=UserResponse, dependencies=[Depends(require_csrf)])
async def update_me(
    payload: ProfileUpdateRequest, db: DbSession, user: CurrentUser
) -> UserResponse:
    updated = await auth_service.update_profile(db, user, payload.display_name)
    return auth_service.user_response(updated)


@router.delete("/me", dependencies=[Depends(require_csrf)])
async def delete_me(
    payload: DeleteAccountRequest,
    request: Request,
    response: Response,
    db: DbSession,
    user: CurrentUser,
) -> dict[str, str]:
    await auth_service.delete_account(db, request, user, payload.password)
    auth_service.clear_session_cookie(response)
    return {"status": "ok"}
