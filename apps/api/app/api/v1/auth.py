"""First-party authentication routes: login, refresh rotation, logout, sessions, password change."""

import asyncio
import contextlib
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    _extract_raw_access_token,
    get_current_user,
    get_db,
    get_email_provider,
    get_rate_limiter,
    get_settings_dep,
)
from app.api.v1.schemas import (
    AuthPublicConfigResponse,
    AuthSessionResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    ResetPasswordConfirmRequest,
    ResetPasswordConfirmResponse,
    ResetTokenValidateRequest,
    ResetTokenValidateResponse,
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
from app.core.logging import get_logger
from app.core.rate_limit import RateLimiter
from app.core.security import (
    constant_time_equals,
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    validate_password_policy,
    verify_password,
)
from app.db.models import PasswordResetToken, User, UserSession
from app.services.audit_service import record_audit_event
from app.services.email_provider import (
    EmailProvider,
    build_password_changed_email,
    build_password_reset_email,
)

logger = get_logger(__name__)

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


@router.get("/config", response_model=AuthPublicConfigResponse)
async def get_public_auth_config(
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> AuthPublicConfigResponse:
    """Return non-secret login options, including demo credentials only when allowed."""
    if not (settings.demo_mode and settings.allow_demo_accounts):
        return AuthPublicConfigResponse(demo_mode=False)
    return AuthPublicConfigResponse(
        demo_mode=True,
        demo_email=settings.demo_readonly_email,
        demo_password="DemoReadOnly1!",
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
    if user is None or settings.is_demo_account_blocked(normalized_email):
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
    if user is None or settings.is_demo_account_blocked(user.email):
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
    request: Request,
    payload: ChangePasswordRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> None:
    """Verify current password, enforce policy, update password, and revoke other sessions."""
    if (
        current_user.email.lower() == settings.demo_readonly_email.lower()
        or current_user.role == "viewer"
    ):
        raise AppError(
            status_code=403,
            title="Password Change Restricted",
            detail="Read-only demo viewer passwords cannot be changed.",
        )
    if not verify_password(payload.current_password, current_user.password_hash):
        raise AppError(
            status_code=400, title="Invalid Password", detail="Current password is incorrect."
        )
    failures = validate_password_policy(payload.new_password, email=current_user.email)
    if failures:
        raise AppError(status_code=422, title="Weak Password", detail=" ".join(failures))

    now = datetime.now(UTC)
    current_user.password_hash = hash_password(payload.new_password)

    # Keep only the active session where the password was updated; revoke other sessions.
    raw_access = _extract_raw_access_token(request)
    claims = decode_access_token(raw_access, settings) if raw_access else None
    revoke_stmt = update(UserSession).where(
        UserSession.user_id == current_user.id,
        UserSession.revoked_at.is_(None),
    )
    if claims:
        with contextlib.suppress(ValueError):
            revoke_stmt = revoke_stmt.where(UserSession.id != UUID(claims.session_id))
    await db.execute(revoke_stmt.values(revoked_at=now))

    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="auth.password_changed",
        target_type="user",
        target_id=str(current_user.id),
        ip_address=_client_ip(request),
    )
    await db.commit()


async def _find_valid_reset_token(
    db: AsyncSession,
    raw_token: str,
    settings: Settings,
) -> tuple[PasswordResetToken, User] | None:
    """Resolve and validate a one-time password reset token using constant-time hash comparison."""
    candidate_digest = hash_token(raw_token.strip())
    stmt = (
        select(PasswordResetToken, User)
        .join(User, PasswordResetToken.user_id == User.id)
        .where(PasswordResetToken.token_hash == candidate_digest)
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        return None
    token_row, user = row
    if not constant_time_equals(token_row.token_hash, candidate_digest):
        return None
    if token_row.used_at is not None:
        return None
    now = datetime.now(UTC)
    expires_at = (
        token_row.expires_at
        if token_row.expires_at.tzinfo
        else token_row.expires_at.replace(tzinfo=UTC)
    )
    if expires_at <= now:
        return None
    if not user.is_active or user.deleted_at is not None:
        return None
    if user.email.lower() == settings.demo_readonly_email.lower():
        return None
    return token_row, user


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
async def forgot_password(
    request: Request,
    payload: ForgotPasswordRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    email_provider: Annotated[EmailProvider | None, Depends(get_email_provider)],
) -> ForgotPasswordResponse:
    """Request a password reset email without revealing whether an account exists."""
    if email_provider is None:
        raise AppError(
            status_code=503,
            title="Email Delivery Unavailable",
            detail="Self-service password recovery is disabled. Contact an administrator.",
        )

    started = time.monotonic()
    ip = _client_ip(request)
    normalized_email = payload.email.strip().lower()

    await rate_limiter.check(f"auth:forgot:ip:{ip}", limit=20, window_seconds=3600)
    await rate_limiter.check(f"auth:forgot:email:{normalized_email}", limit=5, window_seconds=3600)

    is_demo = normalized_email == settings.demo_readonly_email.lower()
    user = (
        None
        if is_demo
        else (
            await db.execute(
                select(User).where(
                    User.email == normalized_email,
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
    )

    if user is not None:
        now = datetime.now(UTC)
        await db.execute(
            update(PasswordResetToken)
            .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
            .values(used_at=now)
        )
        raw_token = generate_opaque_token(32)
        token_row = PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=now + timedelta(minutes=settings.password_reset_token_ttl_minutes),
            created_ip=ip,
        )
        db.add(token_row)
        await record_audit_event(
            db,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="auth.password_reset_requested",
            target_type="user",
            target_id=str(user.id),
            ip_address=ip,
        )
        await db.commit()

        reset_url = f"{settings.frontend_base_url.rstrip('/')}/reset-password?token={raw_token}"
        email_msg = build_password_reset_email(
            to_email=user.email,
            full_name=user.full_name,
            reset_url=reset_url,
            ttl_minutes=settings.password_reset_token_ttl_minutes,
            request_ip=ip,
            requested_at=now,
        )
        try:
            await email_provider.send_email(email_msg)
        except Exception as exc:
            logger.warning("password_reset_email_failed", error=str(exc))
    else:
        # Equalize response timing to reduce account-enumeration side channels.
        hash_token(normalized_email)

    elapsed = time.monotonic() - started
    min_floor = 0.05
    if elapsed < min_floor:
        await asyncio.sleep(min_floor - elapsed)

    return ForgotPasswordResponse(
        message="If an account exists for that email address, we have sent a password reset link."
    )


@router.post("/reset-password/validate", response_model=ResetTokenValidateResponse)
async def validate_reset_password_token(
    request: Request,
    payload: ResetTokenValidateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> ResetTokenValidateResponse:
    """Check whether a one-time password reset token is active and unconsumed."""
    ip = _client_ip(request)
    await rate_limiter.check(f"auth:resetval:ip:{ip}", limit=30, window_seconds=3600)
    resolved = await _find_valid_reset_token(db, payload.token, settings)
    if resolved is None:
        return ResetTokenValidateResponse(
            valid=False,
            message="This password reset link is invalid, already used, or expired.",
        )
    return ResetTokenValidateResponse(valid=True, message="Reset link is valid.")


@router.post("/reset-password", response_model=ResetPasswordConfirmResponse)
async def confirm_reset_password(
    request: Request,
    response: Response,
    payload: ResetPasswordConfirmRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    email_provider: Annotated[EmailProvider | None, Depends(get_email_provider)],
) -> ResetPasswordConfirmResponse:
    """Validate token, update password, clear lockout, and revoke active sessions."""
    ip = _client_ip(request)
    await rate_limiter.check(f"auth:reset:ip:{ip}", limit=20, window_seconds=3600)

    resolved = await _find_valid_reset_token(db, payload.token, settings)
    if resolved is None:
        await asyncio.sleep(0.05)
        raise AppError(
            status_code=400,
            title="Invalid Reset Link",
            detail="This password reset link is invalid, already used, or expired.",
        )

    token_row, user = resolved
    failures = validate_password_policy(payload.new_password, email=user.email)
    if failures:
        raise AppError(status_code=422, title="Weak Password", detail=" ".join(failures))

    now = datetime.now(UTC)
    user.password_hash = hash_password(payload.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None

    await db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=now)
    )
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await record_audit_event(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="auth.password_reset_completed",
        target_type="user",
        target_id=str(user.id),
        ip_address=ip,
    )
    await db.commit()

    _clear_auth_cookies(response, settings)

    if email_provider is not None:
        try:
            await email_provider.send_email(
                build_password_changed_email(
                    to_email=user.email,
                    full_name=user.full_name,
                    changed_at=now,
                )
            )
        except Exception as exc:
            logger.warning("password_changed_confirmation_failed", error=str(exc))

    return ResetPasswordConfirmResponse(
        message="Your password has been updated. Sign in with your new password."
    )
