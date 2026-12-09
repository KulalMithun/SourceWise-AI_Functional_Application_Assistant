"""Admin routes: user management, project access mapping, audit log, ingestion runs, LLM usage."""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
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
    LLMProviderConfigCreateRequest,
    LLMProviderConfigResponse,
    LLMProviderConfigUpdateRequest,
    LLMProviderTestRequest,
    LLMProviderTestResponse,
    LLMUsageSummaryResponse,
    ModelCapabilitySchema,
    PaginatedResponse,
    ProjectMemberAssignRequest,
    ProjectMemberResponse,
    ProviderPresetResponse,
    ProviderPresetsListResponse,
    UserSummary,
)
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.core.security import (
    TokenEncryptor,
    generate_opaque_token,
    hash_password,
    hash_token,
    validate_password_policy,
)
from app.core.ssrf import validate_llm_base_url
from app.db.models import (
    AuditLog,
    IngestionRun,
    LLMProviderConfig,
    LLMUsage,
    PasswordResetToken,
    Project,
    ProjectMember,
    User,
    UserSession,
)
from app.llm.factory import test_provider_connection
from app.llm.presets import (
    DEFAULT_MODEL_CAPABILITIES,
    PRESETS_BY_ID,
    PRESETS_LAST_VERIFIED,
    PROVIDER_PRESETS,
    mask_api_key_last4,
    resolve_embedding_dimensions,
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

    by_provider_rows = (
        await db.execute(
            select(
                LLMUsage.provider,
                LLMUsage.model,
                func.count(LLMUsage.id),
                func.coalesce(func.sum(LLMUsage.input_tokens), 0),
                func.coalesce(func.sum(LLMUsage.output_tokens), 0),
                func.coalesce(func.sum(LLMUsage.estimated_cost_usd), 0.0),
            )
            .where(LLMUsage.organization_id == admin.organization_id)
            .group_by(LLMUsage.provider, LLMUsage.model)
            .order_by(func.count(LLMUsage.id).desc())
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
        by_provider=[
            {
                "provider": str(row[0]),
                "model": str(row[1]),
                "calls": int(row[2]),
                "input_tokens": int(row[3]),
                "output_tokens": int(row[4]),
                "cost_usd": round(float(row[5]), 6),
            }
            for row in by_provider_rows
        ],
    )


def _validate_optional_provider_url(
    *,
    preset_id: str,
    raw_url: str | None,
    settings: Settings,
) -> str | None:
    cleaned = (raw_url or "").strip()
    if not cleaned:
        preset = PRESETS_BY_ID.get(preset_id)
        cleaned = preset.base_url if preset is not None else ""
    if preset_id in {"anthropic", "fake"} and not cleaned:
        return None
    if preset_id == "custom" and not cleaned:
        raise AppError(
            status_code=422,
            title="Base URL Required",
            detail="Custom OpenAI-compatible providers require a base URL.",
        )
    if cleaned:
        return validate_llm_base_url(cleaned, settings, resolve_dns=True)
    return None


@router.get("/llm-presets", response_model=ProviderPresetsListResponse)
async def list_llm_presets(
    admin: Annotated[User, Depends(require_admin)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> ProviderPresetsListResponse:
    """Return verified LLM/embedding provider presets and default model capabilities."""
    _ = admin
    return ProviderPresetsListResponse(
        last_verified=PRESETS_LAST_VERIFIED,
        allow_local_llm=settings.allow_local_llm,
        presets=[
            ProviderPresetResponse(
                id=p.id,
                name=p.name,
                adapter_kind=p.adapter_kind,
                base_url=p.base_url,
                key_help_url=p.key_help_url,
                default_bulk_model=p.default_bulk_model,
                default_answer_model=p.default_answer_model,
                default_embedding_model=p.default_embedding_model,
                requires_api_key=p.requires_api_key,
                is_local=p.is_local,
                free_tier_note=p.free_tier_note,
            )
            for p in PROVIDER_PRESETS
        ],
        default_capabilities=[
            ModelCapabilitySchema(
                model_id=c.model_id,
                context_window=c.context_window,
                supports_tools=c.supports_tools,
                supports_json_mode=c.supports_json_mode,
                supports_streaming=c.supports_streaming,
                input_price_per_million=c.input_price_per_million,
                output_price_per_million=c.output_price_per_million,
                rpm_limit=c.rpm_limit,
                tpm_limit=c.tpm_limit,
            )
            for c in DEFAULT_MODEL_CAPABILITIES.values()
        ],
    )


@router.get("/llm-providers", response_model=list[LLMProviderConfigResponse])
async def list_llm_providers(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[LLMProviderConfigResponse]:
    """List encrypted provider configs for the organization without exposing API keys."""
    rows = (
        (
            await db.execute(
                select(LLMProviderConfig)
                .where(LLMProviderConfig.organization_id == admin.organization_id)
                .order_by(LLMProviderConfig.is_default.desc(), LLMProviderConfig.updated_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [LLMProviderConfigResponse.model_validate(r) for r in rows]


@router.post("/llm-providers", response_model=LLMProviderConfigResponse, status_code=201)
async def create_llm_provider(
    payload: LLMProviderConfigCreateRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> LLMProviderConfigResponse:
    """Create and encrypt a provider configuration scoped to org or a project."""
    preset_id = payload.preset.strip().lower()
    if preset_id not in PRESETS_BY_ID and preset_id != "fake":
        raise AppError(
            status_code=422,
            title="Unsupported Provider Preset",
            detail=f"Unknown provider preset '{payload.preset}'.",
        )

    if payload.project_id is not None:
        proj = (
            await db.execute(
                select(Project).where(
                    Project.id == payload.project_id,
                    Project.organization_id == admin.organization_id,
                    Project.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if proj is None:
            raise AppError(status_code=404, title="Project Not Found", detail="Project not found.")

    validated_base = _validate_optional_provider_url(
        preset_id=preset_id, raw_url=payload.base_url, settings=settings
    )
    validated_emb_base = (
        validate_llm_base_url(payload.embedding_base_url, settings, resolve_dns=True)
        if payload.embedding_base_url and payload.embedding_base_url.strip()
        else None
    )
    fb_preset = payload.fallback_preset.strip().lower() if payload.fallback_preset else None
    validated_fb_base = (
        _validate_optional_provider_url(
            preset_id=fb_preset, raw_url=payload.fallback_base_url, settings=settings
        )
        if fb_preset
        else None
    )

    encryptor = TokenEncryptor.from_settings(settings)
    raw_key = payload.api_key.strip() if payload.api_key and payload.api_key.strip() else None
    raw_emb_key = (
        payload.embedding_api_key.strip()
        if payload.embedding_api_key and payload.embedding_api_key.strip()
        else None
    )
    raw_fb_key = (
        payload.fallback_api_key.strip()
        if payload.fallback_api_key and payload.fallback_api_key.strip()
        else None
    )

    if payload.is_default:
        scope_filter = (
            LLMProviderConfig.project_id == payload.project_id
            if payload.project_id is not None
            else LLMProviderConfig.project_id.is_(None)
        )
        await db.execute(
            update(LLMProviderConfig)
            .where(LLMProviderConfig.organization_id == admin.organization_id, scope_filter)
            .values(is_default=False)
        )

    emb_dims = resolve_embedding_dimensions(
        payload.embedding_model, payload.embedding_dimensions
    )
    cfg = LLMProviderConfig(
        organization_id=admin.organization_id,
        project_id=payload.project_id,
        name=payload.name.strip(),
        preset=preset_id,
        base_url=validated_base,
        encrypted_api_key=encryptor.encrypt(raw_key) if raw_key else None,
        api_key_last4=mask_api_key_last4(raw_key),
        bulk_model=payload.bulk_model.strip(),
        answer_model=payload.answer_model.strip(),
        embedding_provider=payload.embedding_provider.strip().lower(),
        embedding_model=payload.embedding_model.strip(),
        embedding_dimensions=emb_dims,
        embedding_base_url=validated_emb_base,
        encrypted_embedding_api_key=encryptor.encrypt(raw_emb_key) if raw_emb_key else None,
        embedding_api_key_last4=mask_api_key_last4(raw_emb_key),
        fallback_preset=fb_preset,
        fallback_base_url=validated_fb_base,
        fallback_encrypted_api_key=encryptor.encrypt(raw_fb_key) if raw_fb_key else None,
        fallback_api_key_last4=mask_api_key_last4(raw_fb_key),
        fallback_model=payload.fallback_model.strip() if payload.fallback_model else None,
        capabilities_json=payload.capabilities,
        is_active=payload.is_active,
        is_default=payload.is_default,
    )
    db.add(cfg)
    await db.flush()
    await record_audit_event(
        db,
        organization_id=admin.organization_id,
        project_id=payload.project_id,
        actor_user_id=admin.id,
        action="admin.llm_provider_created",
        target_type="llm_provider_config",
        target_id=str(cfg.id),
        details={"preset": cfg.preset, "answer_model": cfg.answer_model},
    )
    await db.commit()
    await db.refresh(cfg)
    return LLMProviderConfigResponse.model_validate(cfg)


@router.patch("/llm-providers/{config_id}", response_model=LLMProviderConfigResponse)
async def update_llm_provider(
    config_id: UUID,
    payload: LLMProviderConfigUpdateRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> LLMProviderConfigResponse:
    """Update an encrypted provider configuration without exposing stored secrets."""
    cfg = (
        await db.execute(
            select(LLMProviderConfig).where(
                LLMProviderConfig.id == config_id,
                LLMProviderConfig.organization_id == admin.organization_id,
            )
        )
    ).scalar_one_or_none()
    if cfg is None:
        raise AppError(
            status_code=404, title="Provider Config Not Found", detail="Configuration not found."
        )

    if payload.name is not None:
        cfg.name = payload.name.strip()
    if payload.preset is not None:
        preset_id = payload.preset.strip().lower()
        if preset_id not in PRESETS_BY_ID and preset_id != "fake":
            raise AppError(
                status_code=422,
                title="Unsupported Provider Preset",
                detail=f"Unknown provider preset '{payload.preset}'.",
            )
        cfg.preset = preset_id

    if payload.base_url is not None or payload.preset is not None:
        raw_base = payload.base_url if payload.base_url is not None else cfg.base_url
        cfg.base_url = _validate_optional_provider_url(
            preset_id=cfg.preset, raw_url=raw_base, settings=settings
        )

    encryptor = TokenEncryptor.from_settings(settings)
    if payload.api_key is not None and payload.api_key.strip():
        raw_k = payload.api_key.strip()
        cfg.encrypted_api_key = encryptor.encrypt(raw_k)
        cfg.api_key_last4 = mask_api_key_last4(raw_k)

    if payload.bulk_model is not None:
        cfg.bulk_model = payload.bulk_model.strip()
    if payload.answer_model is not None:
        cfg.answer_model = payload.answer_model.strip()
    if payload.embedding_provider is not None:
        cfg.embedding_provider = payload.embedding_provider.strip().lower()
    if payload.embedding_model is not None:
        cfg.embedding_model = payload.embedding_model.strip()
        cfg.embedding_dimensions = resolve_embedding_dimensions(
            cfg.embedding_model, payload.embedding_dimensions or cfg.embedding_dimensions
        )
    elif payload.embedding_dimensions is not None:
        cfg.embedding_dimensions = payload.embedding_dimensions

    if payload.embedding_base_url is not None:
        cfg.embedding_base_url = (
            validate_llm_base_url(payload.embedding_base_url, settings, resolve_dns=True)
            if payload.embedding_base_url.strip()
            else None
        )
    if payload.embedding_api_key is not None and payload.embedding_api_key.strip():
        raw_ek = payload.embedding_api_key.strip()
        cfg.encrypted_embedding_api_key = encryptor.encrypt(raw_ek)
        cfg.embedding_api_key_last4 = mask_api_key_last4(raw_ek)

    if payload.fallback_preset is not None:
        cfg.fallback_preset = payload.fallback_preset.strip().lower() or None
    if payload.fallback_base_url is not None:
        cfg.fallback_base_url = (
            validate_llm_base_url(payload.fallback_base_url, settings, resolve_dns=True)
            if payload.fallback_base_url.strip()
            else None
        )
    if payload.fallback_api_key is not None and payload.fallback_api_key.strip():
        raw_fk = payload.fallback_api_key.strip()
        cfg.fallback_encrypted_api_key = encryptor.encrypt(raw_fk)
        cfg.fallback_api_key_last4 = mask_api_key_last4(raw_fk)
    if payload.fallback_model is not None:
        cfg.fallback_model = payload.fallback_model.strip() or None

    if payload.capabilities is not None:
        cfg.capabilities_json = payload.capabilities
    if payload.is_active is not None:
        cfg.is_active = payload.is_active
    if payload.is_default is not None:
        if payload.is_default:
            scope_filter = (
                LLMProviderConfig.project_id == cfg.project_id
                if cfg.project_id is not None
                else LLMProviderConfig.project_id.is_(None)
            )
            await db.execute(
                update(LLMProviderConfig)
                .where(
                    LLMProviderConfig.organization_id == admin.organization_id,
                    scope_filter,
                    LLMProviderConfig.id != cfg.id,
                )
                .values(is_default=False)
            )
        cfg.is_default = payload.is_default

    await record_audit_event(
        db,
        organization_id=admin.organization_id,
        project_id=cfg.project_id,
        actor_user_id=admin.id,
        action="admin.llm_provider_updated",
        target_type="llm_provider_config",
        target_id=str(cfg.id),
        details={"preset": cfg.preset, "answer_model": cfg.answer_model},
    )
    await db.commit()
    await db.refresh(cfg)
    return LLMProviderConfigResponse.model_validate(cfg)


@router.delete("/llm-providers/{config_id}", status_code=204)
async def delete_llm_provider(
    config_id: UUID,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Delete an organization or project LLM provider configuration."""
    cfg = (
        await db.execute(
            select(LLMProviderConfig).where(
                LLMProviderConfig.id == config_id,
                LLMProviderConfig.organization_id == admin.organization_id,
            )
        )
    ).scalar_one_or_none()
    if cfg is None:
        raise AppError(
            status_code=404, title="Provider Config Not Found", detail="Configuration not found."
        )
    await record_audit_event(
        db,
        organization_id=admin.organization_id,
        project_id=cfg.project_id,
        actor_user_id=admin.id,
        action="admin.llm_provider_deleted",
        target_type="llm_provider_config",
        target_id=str(cfg.id),
    )
    await db.delete(cfg)
    await db.commit()


@router.post("/llm-providers/test-draft", response_model=LLMProviderTestResponse)
async def test_draft_llm_provider(
    payload: LLMProviderTestRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> LLMProviderTestResponse:
    """Run a tiny test inference call against draft provider settings."""
    _ = admin
    http_client = getattr(request.app.state, "llm_test_http_client", None)
    result = await test_provider_connection(
        settings=settings,
        preset=payload.preset.strip().lower(),
        base_url=payload.base_url,
        api_key=payload.api_key,
        model=payload.model.strip(),
        http_client=http_client,
    )
    return LLMProviderTestResponse(**result)


@router.post("/llm-providers/{config_id}/test", response_model=LLMProviderTestResponse)
async def test_saved_llm_provider(
    config_id: UUID,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> LLMProviderTestResponse:
    """Test a saved provider configuration and record latency and capabilities."""
    cfg = (
        await db.execute(
            select(LLMProviderConfig).where(
                LLMProviderConfig.id == config_id,
                LLMProviderConfig.organization_id == admin.organization_id,
            )
        )
    ).scalar_one_or_none()
    if cfg is None:
        raise AppError(
            status_code=404, title="Provider Config Not Found", detail="Configuration not found."
        )
    encryptor = TokenEncryptor.from_settings(settings)
    raw_key = encryptor.decrypt(cfg.encrypted_api_key) if cfg.encrypted_api_key else None
    http_client = getattr(request.app.state, "llm_test_http_client", None)

    result = await test_provider_connection(
        settings=settings,
        preset=cfg.preset,
        base_url=cfg.base_url,
        api_key=raw_key,
        model=cfg.answer_model,
        http_client=http_client,
    )
    cfg.last_tested_at = datetime.now(UTC)
    cfg.last_test_status = "ok"
    cfg.last_test_latency_ms = int(result["latency_ms"])
    await db.commit()
    return LLMProviderTestResponse(**result)
