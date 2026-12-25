"""registration, sessions, profiles, and account deletion."""

from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.rate_limit import client_ip
from app.core.security import hash_password, hash_token, new_token, verify_password
from app.db.base import utcnow
from app.models import AuditLog, Session, User
from app.schemas.auth import UserResponse


def normalize_email(email: str) -> str:
    return email.strip().lower()


def user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        created_at=user.created_at,
    )


def _set_cookie(
    response: Response,
    name: str,
    value: str,
    *,
    httponly: bool,
    settings: Settings,
) -> None:
    response.set_cookie(
        name,
        value,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=httponly,
        samesite="lax",
    )


def set_session_cookie(response: Response, token: str, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    _set_cookie(response, cfg.session_cookie_name, token, httponly=True, settings=cfg)


def clear_session_cookie(response: Response, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    response.delete_cookie(cfg.session_cookie_name, path="/")


def ensure_csrf_cookie(request: Request, response: Response) -> str:
    settings = get_settings()
    token = request.cookies.get(settings.csrf_cookie_name)
    if not token:
        token = new_token()
    _set_cookie(response, settings.csrf_cookie_name, token, httponly=False, settings=settings)
    return token


async def write_audit(
    db: AsyncSession,
    *,
    action: str,
    request: Request,
    user_id: UUID | None = None,
    details: dict[str, str] | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            ip_address=client_ip(request),
            user_agent=(request.headers.get("user-agent") or "")[:300] or None,
            details=details or {},
        )
    )


async def create_session(db: AsyncSession, user: User, request: Request) -> str:
    settings = get_settings()
    token = new_token()
    db.add(
        Session(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=utcnow() + timedelta(hours=settings.session_ttl_hours),
            user_agent=(request.headers.get("user-agent") or "")[:300] or None,
            ip_address=client_ip(request),
        )
    )
    return token


async def get_user_by_session_token(db: AsyncSession, token: str) -> User | None:
    result = await db.execute(select(Session).where(Session.token_hash == hash_token(token)))
    session = result.scalar_one_or_none()
    if session is None or session.revoked_at is not None or session.expires_at <= utcnow():
        return None
    user = await db.get(User, session.user_id)
    return user


async def register_user(
    db: AsyncSession,
    request: Request,
    *,
    email: str,
    password: str,
    display_name: str | None,
) -> tuple[User, str]:
    settings = get_settings()
    if len(password) < settings.password_min_length:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"password must be at least {settings.password_min_length} characters",
        )
    normalized = normalize_email(email)
    existing = await db.execute(select(User).where(User.email == normalized))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="email already registered")
    name = (display_name or normalized.split("@", 1)[0]).strip()
    user = User(email=normalized, password_hash=hash_password(password), display_name=name)
    db.add(user)
    await db.flush()
    token = await create_session(db, user, request)
    await write_audit(db, action="auth.register", request=request, user_id=user.id)
    await db.commit()
    await db.refresh(user)
    return user, token


async def login_user(
    db: AsyncSession, request: Request, *, email: str, password: str
) -> tuple[User, str]:
    normalized = normalize_email(email)
    result = await db.execute(select(User).where(User.email == normalized))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(password, user.password_hash):
        await write_audit(
            db,
            action="auth.login_failed",
            request=request,
            details={"email": normalized},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid email or password"
        )
    token = await create_session(db, user, request)
    await write_audit(db, action="auth.login", request=request, user_id=user.id)
    await db.commit()
    return user, token


async def logout_user(db: AsyncSession, request: Request, token: str | None) -> None:
    if token:
        result = await db.execute(select(Session).where(Session.token_hash == hash_token(token)))
        session = result.scalar_one_or_none()
        if session is not None and session.revoked_at is None:
            session.revoked_at = utcnow()
            await write_audit(db, action="auth.logout", request=request, user_id=session.user_id)
            await db.commit()


async def update_profile(db: AsyncSession, user: User, display_name: str) -> User:
    user.display_name = display_name.strip()
    user.updated_at = utcnow()
    await db.commit()
    await db.refresh(user)
    return user


async def delete_account(db: AsyncSession, request: Request, user: User, password: str) -> None:
    if not verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid email or password"
        )
    await write_audit(db, action="auth.account_deleted", request=request, user_id=user.id)
    await db.delete(user)
    await db.commit()
