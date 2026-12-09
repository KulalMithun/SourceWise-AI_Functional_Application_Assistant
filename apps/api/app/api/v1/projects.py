"""Project connection wizard, listing, detail, re-sync, and deletion routes."""

import re
import shutil
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_authorized_project,
    get_current_user,
    get_db,
    get_git_provider,
    get_rate_limiter,
    get_settings_dep,
    require_non_viewer,
)
from app.api.v1.schemas import (
    IngestionRunResponse,
    LLMWorkspaceStatusResponse,
    PaginatedResponse,
    ProjectCreateRequest,
    ProjectResponse,
    RepoValidateRequest,
    RepoValidateResponse,
)
from app.core.config import Settings
from app.core.rate_limit import RateLimiter
from app.core.security import TokenEncryptor
from app.core.ssrf import validate_repo_url
from app.db.models import IngestionRun, Project, ProjectMember, RepoCredential, User
from app.llm.factory import get_effective_llm_config_info
from app.services.audit_service import record_audit_event
from app.services.git_provider import GitProvider

router = APIRouter(prefix="/projects", tags=["Projects"])

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(name: str) -> str:
    slug = _SLUG_RE.sub("-", name.strip().lower()).strip("-")
    return slug[:90] or "project"


async def _enrich_project_response(
    db: AsyncSession,
    *,
    settings: Settings,
    project: Project,
    commits_behind: int | None = None,
) -> ProjectResponse:
    """Attach active LLM status and embedding re-index detection to ProjectResponse."""
    info = await get_effective_llm_config_info(
        db,
        settings=settings,
        organization_id=project.organization_id,
        project_id=project.id,
    )
    resp = ProjectResponse.model_validate(project)
    resp.commits_behind = commits_behind
    resp.llm_configured = info.configured
    resp.active_llm_provider = info.provider
    resp.active_llm_model = info.answer_model

    if project.status == "ready" and project.embedding_model:
        dim_mismatch = (
            project.embedding_dimensions is not None
            and project.embedding_dimensions != info.embedding_dimensions
        )
        model_mismatch = project.embedding_model != info.embedding_model
        if model_mismatch or dim_mismatch:
            resp.needs_reindex = True
            resp.reindex_reason = (
                f"Indexed with {project.embedding_model} ({project.embedding_dimensions or '?'}d), "
                f"active embedding model is {info.embedding_model} ({info.embedding_dimensions}d). "
                "Re-index required for vector search."
            )
    return resp


@router.get("/llm-status", response_model=LLMWorkspaceStatusResponse)
async def get_workspace_llm_status(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> LLMWorkspaceStatusResponse:
    """Return non-sensitive effective LLM/embedding configuration status for the workspace."""
    info = await get_effective_llm_config_info(
        db, settings=settings, organization_id=current_user.organization_id
    )
    return LLMWorkspaceStatusResponse(
        configured=info.configured,
        source=info.source,
        config_name=info.config_name,
        provider=info.provider,
        bulk_model=info.bulk_model,
        answer_model=info.answer_model,
        embedding_provider=info.embedding_provider,
        embedding_model=info.embedding_model,
        embedding_dimensions=info.embedding_dimensions,
    )


@router.post("/validate", response_model=RepoValidateResponse)
async def validate_repository_connection(
    payload: RepoValidateRequest,
    current_user: Annotated[User, Depends(require_non_viewer)],
    git_provider: Annotated[GitProvider, Depends(get_git_provider)],
) -> RepoValidateResponse:
    """Validate repository URL (SSRF-safe) and read-only token before creating a project."""
    _ = current_user
    info = await git_provider.validate_repository(
        provider=payload.provider,
        repo_url=payload.repo_url,
        token=payload.token,
        branch=payload.branch,
        gitlab_base_url=payload.gitlab_base_url,
    )
    size_mb = round(info.approx_size_kb / 1024, 2)
    return RepoValidateResponse(
        provider=info.provider,
        repo_url=info.repo_url,
        full_name=info.full_name,
        default_branch=info.default_branch,
        approx_size_kb=info.approx_size_kb,
        is_private=info.is_private,
        latest_commit_sha=info.latest_commit_sha,
        message=(
            f"Read access verified for {info.full_name}. "
            f"Default branch is '{info.default_branch}', approx size {size_mb} MB."
        ),
    )


@router.get("", response_model=PaginatedResponse[ProjectResponse])
async def list_projects(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> PaginatedResponse[ProjectResponse]:
    """List projects accessible to the authenticated user."""
    base_filters = [
        Project.organization_id == current_user.organization_id,
        Project.deleted_at.is_(None),
    ]
    if current_user.role != "admin":
        assigned_subquery = select(ProjectMember.project_id).where(
            ProjectMember.user_id == current_user.id
        )
        base_filters.append(Project.id.in_(assigned_subquery))

    total = int(
        (await db.execute(select(func.count(Project.id)).where(*base_filters))).scalar_one()
    )
    rows = (
        (
            await db.execute(
                select(Project)
                .where(*base_filters)
                .order_by(Project.updated_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    items = [await _enrich_project_response(db, settings=settings, project=p) for p in rows]
    return PaginatedResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=ProjectResponse, status_code=201)
async def create_project(
    payload: ProjectCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_non_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    git_provider: Annotated[GitProvider, Depends(get_git_provider)],
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> ProjectResponse:
    """Connect a GitHub/GitLab repository, encrypt its PAT, and optionally queue ingestion."""
    await limiter.check(f"project_create:{current_user.id}", limit=10, window_seconds=300)

    validated_url = validate_repo_url(payload.repo_url, settings, resolve_dns=True)
    repo_info = await git_provider.validate_repository(
        provider=payload.provider,
        repo_url=validated_url,
        token=payload.token,
        branch=payload.branch,
        gitlab_base_url=payload.gitlab_base_url,
    )

    base_slug = _slugify(payload.name)
    slug = base_slug
    suffix = 1
    while (
        await db.execute(
            select(Project.id).where(
                Project.organization_id == current_user.organization_id,
                Project.slug == slug,
            )
        )
    ).scalar_one_or_none() is not None:
        suffix += 1
        slug = f"{base_slug}-{suffix}"

    project = Project(
        organization_id=current_user.organization_id,
        name=payload.name.strip(),
        slug=slug,
        provider=payload.provider,
        repo_url=validated_url,
        gitlab_base_url=payload.gitlab_base_url,
        default_branch=payload.branch or repo_info.default_branch,
        status="queued" if payload.auto_ingest else "pending",
    )
    db.add(project)
    await db.flush()

    # Grant creator membership so non-admin project creators can access their connected project
    db.add(
        ProjectMember(
            project_id=project.id,
            user_id=current_user.id,
            granted_by_user_id=current_user.id,
        )
    )

    if payload.token:
        encryptor = TokenEncryptor.from_settings(settings)
        hint = f"...{payload.token[-4:]}" if len(payload.token) >= 4 else "****"
        db.add(
            RepoCredential(
                project_id=project.id,
                encrypted_token=encryptor.encrypt(payload.token),
                token_hint=hint,
                key_version=1,
            )
        )

    queued_run_id: UUID | None = None
    if payload.auto_ingest:
        run = IngestionRun(
            project_id=project.id,
            trigger_user_id=current_user.id,
            branch=project.default_branch,
            commit_sha=repo_info.latest_commit_sha,
            status="queued",
            idempotency_key=idempotency_key,
        )
        db.add(run)
        await db.flush()
        queued_run_id = run.id

    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        project_id=project.id,
        actor_user_id=current_user.id,
        action="project.connected",
        target_type="project",
        target_id=str(project.id),
        details={"provider": project.provider, "branch": project.default_branch},
    )
    await db.commit()
    await db.refresh(project)

    if queued_run_id is not None:
        arq_pool = getattr(request.app.state, "arq_pool", None)
        if arq_pool is not None:
            await arq_pool.enqueue_job("run_ingestion_job", str(queued_run_id))

    return ProjectResponse.model_validate(project)


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project: Annotated[Project, Depends(get_authorized_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    git_provider: Annotated[GitProvider, Depends(get_git_provider)],
    check_remote: bool = Query(default=False),
) -> ProjectResponse:
    """Return project detail and optionally check how many commits behind remote it is."""
    commits_behind: int | None = None
    if check_remote and project.analyzed_commit_sha:
        cred = (
            await db.execute(select(RepoCredential).where(RepoCredential.project_id == project.id))
        ).scalar_one_or_none()
        token: str | None = None
        if cred is not None:
            token = TokenEncryptor.from_settings(settings).decrypt(cred.encrypted_token)
        commits_behind = await git_provider.count_commits_behind(
            provider="gitlab" if project.provider == "gitlab" else "github",
            repo_url=project.repo_url,
            token=token,
            branch=project.default_branch,
            analyzed_commit_sha=project.analyzed_commit_sha,
            gitlab_base_url=project.gitlab_base_url,
        )

    return await _enrich_project_response(
        db, settings=settings, project=project, commits_behind=commits_behind
    )


@router.post("/{project_id}/resync", response_model=IngestionRunResponse, status_code=202)
async def resync_project(
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(require_non_viewer)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> IngestionRunResponse:
    """Queue a manual re-sync ingestion run for an authorized project."""
    await limiter.check(f"ingest:{current_user.id}:{project.id}", limit=6, window_seconds=300)

    if idempotency_key:
        existing_run = (
            await db.execute(
                select(IngestionRun).where(
                    IngestionRun.project_id == project.id,
                    IngestionRun.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing_run is not None:
            return IngestionRunResponse.model_validate(existing_run)

    run = IngestionRun(
        project_id=project.id,
        trigger_user_id=current_user.id,
        branch=project.default_branch,
        status="queued",
        idempotency_key=idempotency_key,
    )
    project.status = "queued"
    db.add(run)
    await db.flush()
    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        project_id=project.id,
        actor_user_id=current_user.id,
        action="project.resync_queued",
        target_type="ingestion_run",
        target_id=str(run.id),
    )
    await db.commit()
    await db.refresh(run)

    arq_pool = getattr(request.app.state, "arq_pool", None)
    if arq_pool is not None:
        await arq_pool.enqueue_job("run_ingestion_job", str(run.id))

    return IngestionRunResponse.model_validate(run)


@router.delete("/{project_id}", status_code=204)
async def delete_project(
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(require_non_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> None:
    """Permanently delete a project and purge all repo-derived files, vectors, and artifacts."""
    project_id_str = str(project.id)
    org_id = project.organization_id

    await record_audit_event(
        db,
        organization_id=org_id,
        actor_user_id=current_user.id,
        action="project.deleted",
        target_type="project",
        target_id=project_id_str,
        details={"project_name": project.name},
    )
    await db.delete(project)
    await db.commit()

    # Clean up generated document artifacts on disk
    artifact_dir = Path(settings.artifact_storage_dir) / project_id_str
    if artifact_dir.exists() and artifact_dir.is_dir():
        shutil.rmtree(artifact_dir, ignore_errors=True)
