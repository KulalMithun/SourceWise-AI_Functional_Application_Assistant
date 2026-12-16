"""Enhancement impact analysis endpoint."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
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
from app.db.models import ImpactAnalysis, Project, User
from app.impact.service import analyze_proposed_enhancement
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/projects/{project_id}", tags=["Impact Analysis"])


class ImpactAnalysisRequest(BaseModel):
    proposed_change: str = Field(min_length=5, max_length=2000)


@router.get("/impact-analyses")
async def list_impact_analyses(
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, object]:
    """List saved impact analysis threads for the project."""
    rows = (
        (
            await db.execute(
                select(ImpactAnalysis)
                .where(
                    ImpactAnalysis.project_id == project.id,
                    ImpactAnalysis.user_id == current_user.id,
                )
                .order_by(ImpactAnalysis.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "id": str(row.id),
                "title": row.title,
                "proposed_change": row.proposed_change,
                "indicative_complexity": row.indicative_complexity,
                "complexity_score": row.complexity_score,
                "result": row.result_json,
                "created_at": row.created_at.isoformat(),
                "updated_at": row.updated_at.isoformat(),
            }
            for row in rows
        ],
        "total": len(rows),
        "limit": limit,
        "offset": offset,
    }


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

    proposed_change = payload.proposed_change.strip()
    result = await analyze_proposed_enhancement(
        db,
        project=project,
        user_id=current_user.id,
        proposed_change=proposed_change,
        settings=settings,
    )
    record = ImpactAnalysis(
        project_id=project.id,
        user_id=current_user.id,
        title=proposed_change[:100],
        proposed_change=proposed_change,
        indicative_complexity=str(result["indicative_complexity"]),
        complexity_score=int(result["complexity_score"]),
        result_json=result,
    )
    db.add(record)
    await db.flush()
    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        project_id=project.id,
        actor_user_id=current_user.id,
        action="impact.analyzed",
        target_type="impact_analysis",
        target_id=str(record.id),
        details={"complexity": result["indicative_complexity"]},
    )
    await db.commit()
    return {**result, "id": str(record.id)}


@router.delete("/impact-analyses/{analysis_id}", status_code=204)
async def delete_impact_analysis(
    analysis_id: UUID,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Delete a saved impact analysis thread."""
    record = (
        await db.execute(
            select(ImpactAnalysis).where(
                ImpactAnalysis.id == analysis_id,
                ImpactAnalysis.project_id == project.id,
                ImpactAnalysis.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if record is None:
        raise AppError(
            status_code=404,
            title="Impact Analysis Not Found",
            detail="Impact analysis thread not found.",
        )

    await db.delete(record)
    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        project_id=project.id,
        actor_user_id=current_user.id,
        action="impact.thread_deleted",
        target_type="impact_analysis",
        target_id=str(analysis_id),
    )
    await db.commit()
