"""Enhancement impact analysis endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_authorized_project,
    get_current_user,
    get_db,
    get_rate_limiter,
    get_settings_dep,
)
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.rate_limit import RateLimiter
from app.db.models import Project, User
from app.impact.service import analyze_proposed_enhancement
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/projects/{project_id}", tags=["Impact Analysis"])


class ImpactAnalysisRequest(BaseModel):
    proposed_change: str = Field(min_length=5, max_length=2000)


@router.post("/impact-analysis")
async def run_impact_analysis(
    payload: ImpactAnalysisRequest,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> dict[str, object]:
    """Run deterministic graph-signal complexity scoring and functional impact analysis."""
    await limiter.check(f"impact:{current_user.id}:{project.id}", limit=20, window_seconds=60)
    if project.status != "ready":
        raise AppError(
            status_code=409,
            title="Project Not Ready",
            detail="Run repository ingestion before analyzing enhancement impact.",
        )

    result = await analyze_proposed_enhancement(
        db,
        project=project,
        user_id=current_user.id,
        proposed_change=payload.proposed_change.strip(),
        settings=settings,
    )
    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        project_id=project.id,
        actor_user_id=current_user.id,
        action="impact.analyzed",
        target_type="project",
        target_id=str(project.id),
        details={"complexity": result["indicative_complexity"]},
    )
    await db.commit()
    return result
