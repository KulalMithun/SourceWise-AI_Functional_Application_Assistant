"""First-party authentication routes: login, refresh rotation, logout, sessions, password change."""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_rate_limiter, get_settings_dep
from app.api.v1.schemas import (
    AuthSessionResponse,
    ChangePasswordRequest,
    LoginRequest,
    SessionInfo,
    UserSummary,
)
from app.core.config import Settings
from app.core.csrf import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
)
from app.core.exceptions import AppError
from app.core.rate_limit import RateLimiter
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    validate_password_policy,
    verify_password,
)
from app.db.models import User, UserSession
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _set_auth_cookies(
    response: Response,
    *,
    settings: Settings,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
) -> None:
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.jwt_access_token_ttl_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.jwt_refresh_token_ttl_days * 86400,
        path="/api/v1/auth",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.jwt_refresh_token_ttl_days * 86400,
        path="/",
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    for name, path in (
        (ACCESS_COOKIE_NAME, "/"),
        (REFRESH_COOKIE_NAME, "/api/v1/auth"),
        (CSRF_COOKIE_NAME, "/"),
    ):
        response.delete_cookie(
            key=name,
            path=path,
            secure=settings.cookie_secure,
            samesite=settings.cookie_samesite,
        )


@router.post("/login", response_model=AuthSessionResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> AuthSessionResponse:
    """Authenticate user, enforce lockout backoff, and issue cookie + CSRF tokens."""
    ip = _client_ip(request)
    await limiter.check(f"login:{ip}", limit=20, window_seconds=60)

    normalized_email = payload.email.strip().lower()
    stmt = select(User).where(User.email == normalized_email, User.deleted_at.is_(None))
    user = (await db.execute(stmt)).scalar_one_or_none()

    now = datetime.now(UTC)
    if user is None:
        # Constant-ish work to reduce user-enumeration timing signal
        verify_password(
            payload.password,
            "$argon2id$v=19$m=65536,t=2,p=2$AAAAAAAAAAAAAAAAAAAAAA$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
        )
        raise AppError(
            status_code=401,
            title="Invalid Credentials",
            detail="Email or password is incorrect.",
        )

    if not user.is_active:
        raise AppError(
            status_code=403,
            title="Account Deactivated",
            detail="Your account has been deactivated by an administrator.",
        )

    if user.locked_until is not None:
        locked_until = (
            user.locked_until if user.locked_until.tzinfo else user.locked_until.replace(tzinfo=UTC)
        )
        if locked_until > now:
            remaining = max(1, int((locked_until - now).total_seconds()))
            raise AppError(
                status_code=429,
                title="Account Temporarily Locked",
                detail=f"Too many failed login attempts. Try again in {remaining} seconds.",
                headers={"Retry-After": str(remaining)},
            )

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.login_max_failed_attempts:
            exponent = min(user.failed_login_attempts - settings.login_max_failed_attempts, 6)
            lock_seconds = settings.login_lockout_base_seconds * (2**exponent)
            user.locked_until = now + timedelta(seconds=lock_seconds)
        await record_audit_event(
            db,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="auth.login_failed",
            target_type="user",
            target_id=str(user.id),
            ip_address=ip,
            details={"attempts": user.failed_login_attempts},
        )
        await db.commit()
        raise AppError(
            status_code=401,
            title="Invalid Credentials",
            detail="Email or password is incorrect.",
        )

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now

    raw_refresh = generate_opaque_token(32)
    csrf_token = generate_opaque_token(24)
    family_id = uuid4()
    session_row = UserSession(
        user_id=user.id,
        family_id=family_id,
        refresh_token_hash=hash_token(raw_refresh),
        expires_at=now + timedelta(days=settings.jwt_refresh_token_ttl_days),
        user_agent=request.headers.get("User-Agent", "")[:512],
        ip_address=ip,
    )
    db.add(session_row)
    await db.flush()

    access_token = create_access_token(
        settings=settings,
        user_id=str(user.id),
        email=user.email,
        role=user.role,
        org_id=str(user.organization_id),
        session_id=str(session_row.id),
    )

    await record_audit_event(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="auth.login_succeeded",
        target_type="session",
        target_id=str(session_row.id),
        ip_address=ip,
    )
    await db.commit()

    _set_auth_cookies(
        response,
        settings=settings,
        access_token=access_token,
        refresh_token=raw_refresh,
        csrf_token=csrf_token,
    )
    return AuthSessionResponse(
        user=UserSummary.model_validate(user),
        csrf_token=csrf_token,
        access_token=access_token if settings.app_env == "test" else None,
    )


@router.post("/refresh", response_model=AuthSessionResponse)
async def refresh_session(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> AuthSessionResponse:
    """Rotate refresh token; revoke entire token family if reuse of a rotated token is detected."""
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise AppError(
            status_code=401,
            title="Refresh Token Missing",
            detail="No active refresh cookie found.",
        )

    token_digest = hash_token(raw_refresh)
    stmt = select(UserSession).where(UserSession.refresh_token_hash == token_digest)
    existing = (await db.execute(stmt)).scalar_one_or_none()
    now = datetime.now(UTC)

    if existing is None:
        raise AppError(status_code=401, title="Invalid Refresh Token", detail="Session not found.")

    if existing.revoked_at is not None:
        # Refresh token reuse detected -> revoke entire token family immediately
        await db.execute(
            update(UserSession)
            .where(UserSession.family_id == existing.family_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await db.commit()
        _clear_auth_cookies(response, settings)
        raise AppError(
            status_code=401,
            title="Session Compromised",
            detail="Refresh token reuse detected. All sessions in this family were revoked.",
        )

    expires_at = (
        existing.expires_at
        if existing.expires_at.tzinfo
        else existing.expires_at.replace(tzinfo=UTC)
    )
    if expires_at <= now:
        existing.revoked_at = now
        await db.commit()
        _clear_auth_cookies(response, settings)
        raise AppError(status_code=401, title="Session Expired", detail="Please log in again.")

    user = (
        await db.execute(
            select(User).where(
                User.id == existing.user_id, User.is_active.is_(True), User.deleted_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if user is None:
        raise AppError(status_code=401, title="Account Unavailable", detail="User is inactive.")

    # Rotate refresh token
    existing.revoked_at = now
    new_raw_refresh = generate_opaque_token(32)
    new_csrf = generate_opaque_token(24)
    new_session = UserSession(
        user_id=user.id,
        family_id=existing.family_id,
        refresh_token_hash=hash_token(new_raw_refresh),
        expires_at=now + timedelta(days=settings.jwt_refresh_token_ttl_days),
        user_agent=request.headers.get("User-Agent", "")[:512],
        ip_address=_client_ip(request),
    )
    db.add(new_session)
    await db.flush()

    access_token = create_access_token(
        settings=settings,
        user_id=str(user.id),
        email=user.email,
        role=user.role,
        org_id=str(user.organization_id),
        session_id=str(new_session.id),
    )
    await db.commit()

    _set_auth_cookies(
        response,
        settings=settings,
        access_token=access_token,
        refresh_token=new_raw_refresh,
        csrf_token=new_csrf,
    )
    return AuthSessionResponse(
        user=UserSummary.model_validate(user),
        csrf_token=new_csrf,
        access_token=access_token if settings.app_env == "test" else None,
    )


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> None:
    """Revoke current refresh session and clear cookies."""
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if raw_refresh:
        token_digest = hash_token(raw_refresh)
        await db.execute(
            update(UserSession)
            .where(UserSession.refresh_token_hash == token_digest, UserSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
        await db.commit()
    _clear_auth_cookies(response, settings)


@router.post("/logout-all", status_code=204)
async def logout_all(
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> None:
    """Sign out everywhere by revoking all active sessions for the authenticated user."""
    now = datetime.now(UTC)
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == current_user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="auth.logout_all",
        target_type="user",
        target_id=str(current_user.id),
    )
    await db.commit()
    _clear_auth_cookies(response, settings)


@router.get("/me", response_model=UserSummary)
async def get_me(current_user: Annotated[User, Depends(get_current_user)]) -> UserSummary:
    """Return authenticated user profile."""
    return UserSummary.model_validate(current_user)


@router.get("/sessions", response_model=list[SessionInfo])
async def list_my_sessions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[SessionInfo]:
    """List active sessions for the current user."""
    now = datetime.now(UTC)
    stmt = (
        select(UserSession)
        .where(
            UserSession.user_id == current_user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.created_at.desc())
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [SessionInfo.model_validate(r) for r in rows]


@router.post("/change-password", status_code=204)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Verify current password, enforce complexity policy, and update password hash."""
    if current_user.role == "viewer":
        raise AppError(
            status_code=403,
            title="Password Change Restricted",
            detail="Read-only demo viewer passwords cannot be changed.",
        )
    if not verify_password(payload.current_password, current_user.password_hash):
        raise AppError(
            status_code=400, title="Invalid Password", detail="Current password is incorrect."
        )
    failures = validate_password_policy(payload.new_password)
    if failures:
        raise AppError(status_code=422, title="Weak Password", detail=" ".join(failures))
    current_user.password_hash = hash_password(payload.new_password)
    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="auth.password_changed",
        target_type="user",
        target_id=str(current_user.id),
    )
    await db.commit()
