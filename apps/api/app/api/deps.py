"""FastAPI dependencies for authentication, CSRF, rate limiting, and tenant isolation."""

from collections.abc import AsyncGenerator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.csrf import ACCESS_COOKIE_NAME, verify_csrf_if_cookie_auth
from app.core.exceptions import AppError
from app.core.logging import bind_contextvars
from app.core.rate_limit import RateLimiter
from app.core.security import decode_access_token
from app.db.models import Project, ProjectMember, User, UserSession
from app.db.session import get_db_session
from app.services.email_provider import EmailProvider, build_email_provider
from app.services.git_provider import GitProvider, HttpGitProvider

_rate_limiter_singleton: RateLimiter | None = None


def get_settings_dep(request: Request) -> Settings:
    """Provide application settings from app state or global cache."""
    app_settings: Settings | None = getattr(request.app.state, "settings", None)
    return app_settings or get_settings()


async def get_redis_client(request: Request) -> Redis | None:
    """Return shared async Redis client stored on app.state if configured."""
    return getattr(request.app.state, "redis", None)


def get_rate_limiter(request: Request) -> RateLimiter:
    """Return shared RateLimiter instance."""
    global _rate_limiter_singleton
    redis_client = getattr(request.app.state, "redis", None)
    app_limiter: RateLimiter | None = getattr(request.app.state, "rate_limiter", None)
    if app_limiter is not None:
        return app_limiter
    if _rate_limiter_singleton is None:
        _rate_limiter_singleton = RateLimiter(redis_client)
    return _rate_limiter_singleton


def get_git_provider(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> GitProvider:
    """Return configured GitProvider (overridable via app.state in tests)."""
    custom: GitProvider | None = getattr(request.app.state, "git_provider", None)
    if custom is not None:
        return custom
    return HttpGitProvider(settings)


def get_email_provider(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> EmailProvider | None:
    """Return configured EmailProvider (overridable via app.state in tests)."""
    if hasattr(request.app.state, "email_provider"):
        custom: EmailProvider | None = request.app.state.email_provider
        return custom
    return build_email_provider(settings)


async def get_db(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AsyncGenerator[AsyncSession, None]:
    """Yield request-scoped database session."""
    yield session


def _extract_raw_access_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return request.cookies.get(ACCESS_COOKIE_NAME)


async def get_current_user(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> User:
    """Authenticate caller from JWT cookie or Bearer header, verifying active session & CSRF."""
    verify_csrf_if_cookie_auth(request)
    raw_token = _extract_raw_access_token(request)
    if not raw_token:
        raise AppError(
            status_code=401,
            title="Authentication Required",
            detail="Missing access token.",
            error_type="https://sourcewise.dev/problems/unauthenticated",
        )

    claims = decode_access_token(raw_token, settings)
    if claims is None:
        raise AppError(
            status_code=401,
            title="Invalid Session",
            detail="Access token is invalid or expired.",
            error_type="https://sourcewise.dev/problems/invalid-token",
        )

    try:
        user_uuid = UUID(claims.user_id)
        session_uuid = UUID(claims.session_id)
    except ValueError as exc:
        raise AppError(
            status_code=401,
            title="Invalid Session",
            detail="Malformed token subject.",
        ) from exc

    user_stmt = select(User).where(
        User.id == user_uuid,
        User.is_active.is_(True),
        User.deleted_at.is_(None),
    )
    user = (await db.execute(user_stmt)).scalar_one_or_none()
    if user is None or settings.is_demo_account_blocked(user.email):
        raise AppError(
            status_code=401,
            title="Account Unavailable",
            detail="User account is inactive or no longer exists.",
        )

    # Confirm the session has not been revoked ("sign out everywhere" support)
    sess_stmt = select(UserSession).where(
        UserSession.id == session_uuid,
        UserSession.user_id == user.id,
        UserSession.revoked_at.is_(None),
    )
    session_row = (await db.execute(sess_stmt)).scalar_one_or_none()
    if session_row is None:
        raise AppError(
            status_code=401,
            title="Session Revoked",
            detail="This session has been signed out. Please log in again.",
        )

    bind_contextvars(user_id=str(user.id))
    return user


async def require_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require Admin role."""
    if current_user.role != "admin":
        raise AppError(
            status_code=403,
            title="Administrator Role Required",
            detail="You do not have permission to access administrative endpoints.",
            error_type="https://sourcewise.dev/problems/forbidden",
        )
    return current_user


async def require_non_viewer(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Prevent read-only Viewer accounts from mutating workspace resources."""
    if current_user.role == "viewer":
        raise AppError(
            status_code=403,
            title="Read-Only Account",
            detail="Viewer accounts have read-only access and cannot modify resources.",
            error_type="https://sourcewise.dev/problems/read-only",
        )
    return current_user


async def get_authorized_project(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Project:
    """Enforce server-side tenant isolation and user-to-project access mapping."""
    project_stmt = select(Project).where(
        Project.id == project_id,
        Project.organization_id == current_user.organization_id,
        Project.deleted_at.is_(None),
    )
    project = (await db.execute(project_stmt)).scalar_one_or_none()
    if project is None:
        raise AppError(
            status_code=404,
            title="Project Not Found",
            detail="The requested project does not exist or you do not have access.",
        )

    if current_user.role != "admin":
        member_stmt = select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == current_user.id,
        )
        membership = (await db.execute(member_stmt)).scalar_one_or_none()
        if membership is None:
            raise AppError(
                status_code=403,
                title="Project Access Denied",
                detail="You are not assigned to this project. Ask an administrator for access.",
                error_type="https://sourcewise.dev/problems/project-forbidden",
            )

    bind_contextvars(project_id=str(project.id))
    return project
