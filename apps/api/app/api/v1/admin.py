"""Admin routes: user management, project access mapping, audit log, ingestion runs, LLM usage."""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_email_provider, get_settings_dep, require_admin
from app.api.v1.schemas import (
    AdminCreateUserRequest,
    AdminResetLinkRequest,
    AdminResetLinkResponse,
    AdminResetPasswordRequest,
    AdminUpdateUserRequest,
    AuditLogResponse,
    IngestionRunResponse,
    LLMUsageSummaryResponse,
    PaginatedResponse,
    ProjectMemberAssignRequest,
    ProjectMemberResponse,
    UserSummary,
)
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.core.security import (
    generate_opaque_token,
    hash_password,
    hash_token,
    validate_password_policy,
)
from app.db.models import (
    AuditLog,
    IngestionRun,
    LLMUsage,
    PasswordResetToken,
    Project,
    ProjectMember,
    User,
    UserSession,
)
from app.services.audit_service import record_audit_event
from app.services.email_provider import EmailProvider, build_password_reset_email

logger = get_logger(__name__)

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/users", response_model=PaginatedResponse[UserSummary])
async def list_users(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> PaginatedResponse[UserSummary]:
    """List users within the admin's organization."""
    base_filter = (User.organization_id == admin.organization_id, User.deleted_at.is_(None))
    total = int((await db.execute(select(func.count(User.id)).where(*base_filter))).scalar_one())
    rows = (
        (
            await db.execute(
                select(User)
                .where(*base_filter)
                .order_by(User.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return PaginatedResponse(
        items=[UserSummary.model_validate(u) for u in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/users", response_model=UserSummary, status_code=201)
async def create_user(
    payload: AdminCreateUserRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserSummary:
    """Create a new user account inside the admin's organization."""
    normalized_email = payload.email.strip().lower()
    existing = (
        await db.execute(select(User).where(User.email == normalized_email))
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            status_code=409,
            title="Email Already Exists",
            detail="A user with that email address already exists.",
        )

    failures = validate_password_policy(payload.password, email=normalized_email)
    if failures:
        raise AppError(status_code=422, title="Weak Password", detail=" ".join(failures))

    user = User(
        organization_id=admin.organization_id,
        email=normalized_email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    await record_audit_event(
        db,
        organization_id=admin.organization_id,
        actor_user_id=admin.id,
        action="admin.user_created",
        target_type="user",
        target_id=str(user.id),
        details={"role": user.role},
    )
    await db.commit()
    await db.refresh(user)
    return UserSummary.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserSummary)
async def update_user(
    user_id: UUID,
    payload: AdminUpdateUserRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserSummary:
    """Update user role, name, or active status; revokes sessions if deactivated."""
    target = (
        await db.execute(
            select(User).where(
                User.id == user_id,
                User.organization_id == admin.organization_id,
                User.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise AppError(status_code=404, title="User Not Found", detail="Target user not found.")

    if target.id == admin.id and payload.is_active is False:
        raise AppError(
            status_code=400,
            title="Invalid Operation",
            detail="Administrators cannot deactivate their own account.",
        )

    if payload.full_name is not None:
        target.full_name = payload.full_name.strip()
    if payload.role is not None:
        target.role = payload.role
    if payload.is_active is not None:
        target.is_active = payload.is_active
        if not payload.is_active:
            await db.execute(
                update(UserSession)
                .where(UserSession.user_id == target.id, UserSession.revoked_at.is_(None))
                .values(revoked_at=datetime.now(UTC))
            )

    await record_audit_event(
        db,
        organization_id=admin.organization_id,
        actor_user_id=admin.id,
        action="admin.user_updated",
        target_type="user",
        target_id=str(target.id),
        details={"role": target.role, "is_active": target.is_active},
    )
    await db.commit()
    await db.refresh(target)
    return UserSummary.model_validate(target)


@router.post("/users/{user_id}/reset-password", status_code=204)
async def reset_user_password(
    user_id: UUID,
    payload: AdminResetPasswordRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> None:
    """Reset a user's password and revoke all their active sessions."""
    target = (
        await db.execute(
            select(User).where(
                User.id == user_id,
                User.organization_id == admin.organization_id,
                User.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise AppError(status_code=404, title="User Not Found", detail="Target user not found.")
    if target.email.lower() == settings.demo_readonly_email.lower():
        raise AppError(
            status_code=403,
            title="Demo Account Protected",
            detail="Read-only demo account password cannot be reset.",
        )

    failures = validate_password_policy(payload.new_password, email=target.email)
    if failures:
        raise AppError(status_code=422, title="Weak Password", detail=" ".join(failures))

    target.password_hash = hash_password(payload.new_password)
    target.failed_login_attempts = 0
    target.locked_until = None
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == target.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await record_audit_event(
        db,
        organization_id=admin.organization_id,
        actor_user_id=admin.id,
        action="admin.user_password_reset",
        target_type="user",
        target_id=str(target.id),
    )
    await db.commit()


@router.post("/users/{user_id}/reset-link", response_model=AdminResetLinkResponse)
async def create_user_reset_link(
    user_id: UUID,
    payload: AdminResetLinkRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    email_provider: Annotated[EmailProvider | None, Depends(get_email_provider)],
) -> AdminResetLinkResponse:
    """Generate a one-time password reset link and email it or return it once when needed."""
    target = (
        await db.execute(
            select(User).where(
                User.id == user_id,
                User.organization_id == admin.organization_id,
                User.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise AppError(status_code=404, title="User Not Found", detail="Target user not found.")
    if not target.is_active:
        raise AppError(
            status_code=400,
            title="User Inactive",
            detail="Reactivate the account before issuing a password reset link.",
        )
    if target.email.lower() == settings.demo_readonly_email.lower():
        raise AppError(
            status_code=403,
            title="Demo Account Protected",
            detail="Read-only demo account password cannot be reset.",
        )

    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.password_reset_token_ttl_minutes)
    await db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == target.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=now)
    )
    raw_token = generate_opaque_token(32)
    db.add(
        PasswordResetToken(
            user_id=target.id,
            token_hash=hash_token(raw_token),
            expires_at=expires_at,
            created_ip="admin-issued",
        )
    )
    await record_audit_event(
        db,
        organization_id=admin.organization_id,
        actor_user_id=admin.id,
        action="admin.user_reset_link_issued",
        target_type="user",
        target_id=str(target.id),
    )
    await db.commit()

    reset_url = f"{settings.frontend_base_url.rstrip('/')}/reset-password?token={raw_token}"
    emailed = False
    if payload.send_email and email_provider is not None:
        try:
            await email_provider.send_email(
                build_password_reset_email(
                    to_email=target.email,
                    full_name=target.full_name,
                    reset_url=reset_url,
                    ttl_minutes=settings.password_reset_token_ttl_minutes,
                    request_ip="admin-triggered",
                    requested_at=now,
                )
            )
            emailed = True
        except Exception as exc:
            logger.warning("admin_reset_link_email_failed", error=str(exc))

    # Return one-time URL when email delivery was skipped, disabled, or failed.
    returned_url = reset_url if (not emailed or settings.email_provider == "console") else None
    return AdminResetLinkResponse(
        user_id=target.id,
        emailed=emailed,
        expires_at=expires_at,
        reset_url=returned_url,
    )


@router.get("/projects/{project_id}/members", response_model=list[ProjectMemberResponse])
async def list_project_members(
    project_id: UUID,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[ProjectMemberResponse]:
    """List users granted access to a specific project."""
    project = (
        await db.execute(
            select(Project).where(
                Project.id == project_id,
                Project.organization_id == admin.organization_id,
                Project.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if project is None:
        raise AppError(status_code=404, title="Project Not Found", detail="Project not found.")

    stmt = (
        select(ProjectMember, User)
        .join(User, ProjectMember.user_id == User.id)
        .where(ProjectMember.project_id == project.id, User.deleted_at.is_(None))
        .order_by(User.email.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [
        ProjectMemberResponse(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            granted_at=member.created_at,
        )
        for member, user in rows
    ]


@router.post(
    "/projects/{project_id}/members", response_model=ProjectMemberResponse, status_code=201
)
async def assign_project_member(
    project_id: UUID,
    payload: ProjectMemberAssignRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProjectMemberResponse:
    """Grant a user access to a project."""
    project = (
        await db.execute(
            select(Project).where(
                Project.id == project_id,
                Project.organization_id == admin.organization_id,
                Project.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if project is None:
        raise AppError(status_code=404, title="Project Not Found", detail="Project not found.")

    target_user = (
        await db.execute(
            select(User).where(
                User.id == payload.user_id,
                User.organization_id == admin.organization_id,
                User.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if target_user is None:
        raise AppError(status_code=404, title="User Not Found", detail="Target user not found.")

    existing = (
        await db.execute(
            select(ProjectMember).where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id == target_user.id,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        existing = ProjectMember(
            project_id=project.id,
            user_id=target_user.id,
            granted_by_user_id=admin.id,
        )
        db.add(existing)
        await db.flush()
        await record_audit_event(
            db,
            organization_id=admin.organization_id,
            project_id=project.id,
            actor_user_id=admin.id,
            action="admin.project_access_granted",
            target_type="project_member",
            target_id=str(target_user.id),
        )
        await db.commit()
        await db.refresh(existing)

    return ProjectMemberResponse(
        user_id=target_user.id,
        email=target_user.email,
        full_name=target_user.full_name,
        role=target_user.role,
        granted_at=existing.created_at,
    )


@router.delete("/projects/{project_id}/members/{user_id}", status_code=204)
async def revoke_project_member(
    project_id: UUID,
    user_id: UUID,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Revoke a user's access to a project."""
    project = (
        await db.execute(
            select(Project).where(
                Project.id == project_id,
                Project.organization_id == admin.organization_id,
                Project.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if project is None:
        raise AppError(status_code=404, title="Project Not Found", detail="Project not found.")

    membership = (
        await db.execute(
            select(ProjectMember).where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if membership is not None:
        await db.delete(membership)
        await record_audit_event(
            db,
            organization_id=admin.organization_id,
            project_id=project.id,
            actor_user_id=admin.id,
            action="admin.project_access_revoked",
            target_type="project_member",
            target_id=str(user_id),
        )
        await db.commit()


@router.get("/audit-logs", response_model=PaginatedResponse[AuditLogResponse])
async def list_audit_logs(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    action: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> PaginatedResponse[AuditLogResponse]:
    """List audit log records for the organization."""
    filters = [AuditLog.organization_id == admin.organization_id]
    if action:
        filters.append(AuditLog.action == action)

    total = int((await db.execute(select(func.count(AuditLog.id)).where(*filters))).scalar_one())
    rows = (
        (
            await db.execute(
                select(AuditLog)
                .where(*filters)
                .order_by(AuditLog.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return PaginatedResponse(
        items=[AuditLogResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/ingestion-runs", response_model=PaginatedResponse[IngestionRunResponse])
async def list_all_ingestion_runs(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> PaginatedResponse[IngestionRunResponse]:
    """List ingestion runs across all projects in the organization."""
    org_projects = select(Project.id).where(Project.organization_id == admin.organization_id)
    total = int(
        (
            await db.execute(
                select(func.count(IngestionRun.id)).where(IngestionRun.project_id.in_(org_projects))
            )
        ).scalar_one()
    )
    rows = (
        (
            await db.execute(
                select(IngestionRun)
                .where(IngestionRun.project_id.in_(org_projects))
                .order_by(IngestionRun.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return PaginatedResponse(
        items=[IngestionRunResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/usage", response_model=LLMUsageSummaryResponse)
async def get_llm_usage_summary(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LLMUsageSummaryResponse:
    """Aggregate LLM token usage and cost per project for the organization."""
    totals_row = (
        await db.execute(
            select(
                func.count(LLMUsage.id),
                func.coalesce(func.sum(LLMUsage.input_tokens), 0),
                func.coalesce(func.sum(LLMUsage.output_tokens), 0),
                func.coalesce(func.sum(LLMUsage.estimated_cost_usd), 0.0),
            ).where(LLMUsage.organization_id == admin.organization_id)
        )
    ).one()

    cache_hits = int(
        (
            await db.execute(
                select(func.count(LLMUsage.id)).where(
                    LLMUsage.organization_id == admin.organization_id,
                    LLMUsage.cache_hit.is_(True),
                )
            )
        ).scalar_one()
    )

    by_project_rows = (
        await db.execute(
            select(
                LLMUsage.project_id,
                Project.name,
                func.count(LLMUsage.id),
                func.coalesce(func.sum(LLMUsage.input_tokens), 0),
                func.coalesce(func.sum(LLMUsage.output_tokens), 0),
                func.coalesce(func.sum(LLMUsage.estimated_cost_usd), 0.0),
            )
            .outerjoin(Project, Project.id == LLMUsage.project_id)
            .where(LLMUsage.organization_id == admin.organization_id)
            .group_by(LLMUsage.project_id, Project.name)
        )
    ).all()

    return LLMUsageSummaryResponse(
        total_calls=int(totals_row[0]),
        total_input_tokens=int(totals_row[1]),
        total_output_tokens=int(totals_row[2]),
        total_cost_usd=round(float(totals_row[3]), 6),
        cache_hits=cache_hits,
        by_project=[
            {
                "project_id": str(row[0]) if row[0] else None,
                "project_name": row[1] or "Organization / General",
                "calls": int(row[2]),
                "input_tokens": int(row[3]),
                "output_tokens": int(row[4]),
                "cost_usd": round(float(row[5]), 6),
            }
            for row in by_project_rows
        ],
    )
