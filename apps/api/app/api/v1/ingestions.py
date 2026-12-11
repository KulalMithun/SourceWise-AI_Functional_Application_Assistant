"""Ingestion run inspection, cancel/retry controls, SSE progress, and file content."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_authorized_project,
    get_db,
    get_settings_dep,
    require_non_viewer,
)
from app.api.v1.schemas import IngestionRunResponse, IngestionStageResponse
from app.core.config import Settings
from app.core.exceptions import AppError
from app.db.models import IngestionRun, IngestionStage, Project, SourceFile, User
from app.db.session import get_session_factory
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/projects/{project_id}", tags=["Ingestion"])


async def _load_run_with_stages(
    db: AsyncSession, project_id: UUID, run_id: UUID
) -> IngestionRunResponse:
    run = (
        await db.execute(
            select(IngestionRun).where(
                IngestionRun.id == run_id, IngestionRun.project_id == project_id
            )
        )
    ).scalar_one_or_none()
    if run is None:
        raise AppError(status_code=404, title="Ingestion Run Not Found", detail="Run not found.")
    stages = (
        (
            await db.execute(
                select(IngestionStage)
                .where(
                    IngestionStage.ingestion_run_id == run.id,
                    IngestionStage.project_id == project_id,
                )
                .order_by(IngestionStage.stage_order.asc())
            )
        )
        .scalars()
        .all()
    )
    resp = IngestionRunResponse.model_validate(run)
    resp.stages = [IngestionStageResponse.model_validate(s) for s in stages]
    return resp


@router.get("/ingestions", response_model=list[IngestionRunResponse])
async def list_project_ingestions(
    project: Annotated[Project, Depends(get_authorized_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[IngestionRunResponse]:
    """List ingestion runs for an authorized project."""
    runs = (
        (
            await db.execute(
                select(IngestionRun)
                .where(IngestionRun.project_id == project.id)
                .order_by(IngestionRun.created_at.desc())
                .limit(20)
            )
        )
        .scalars()
        .all()
    )
    out: list[IngestionRunResponse] = []
    for r in runs:
        stages = (
            (
                await db.execute(
                    select(IngestionStage)
                    .where(
                        IngestionStage.ingestion_run_id == r.id,
                        IngestionStage.project_id == project.id,
                    )
                    .order_by(IngestionStage.stage_order.asc())
                )
            )
            .scalars()
            .all()
        )
        item = IngestionRunResponse.model_validate(r)
        item.stages = [IngestionStageResponse.model_validate(s) for s in stages]
        out.append(item)
    return out


@router.get("/ingestions/{run_id}", response_model=IngestionRunResponse)
async def get_ingestion_run(
    run_id: UUID,
    project: Annotated[Project, Depends(get_authorized_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> IngestionRunResponse:
    """Return status and per-stage timings for a specific ingestion run."""
    return await _load_run_with_stages(db, project.id, run_id)


@router.post("/ingestions/{run_id}/cancel", response_model=IngestionRunResponse)
async def cancel_ingestion_run(
    run_id: UUID,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(require_non_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> IngestionRunResponse:
    """Request cancellation of a queued or running ingestion job."""
    run = (
        await db.execute(
            select(IngestionRun).where(
                IngestionRun.id == run_id, IngestionRun.project_id == project.id
            )
        )
    ).scalar_one_or_none()
    if run is None:
        raise AppError(status_code=404, title="Ingestion Run Not Found", detail="Run not found.")
    run.cancel_requested = True
    if run.status == "queued":
        run.status = "cancelled"
        project.status = "ready" if project.analyzed_commit_sha else "cancelled"
    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        project_id=project.id,
        actor_user_id=current_user.id,
        action="ingestion.cancel_requested",
        target_type="ingestion_run",
        target_id=str(run.id),
    )
    await db.commit()
    return await _load_run_with_stages(db, project.id, run.id)


@router.post("/ingestions/{run_id}/retry", response_model=IngestionRunResponse, status_code=202)
async def retry_ingestion_run(
    run_id: UUID,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(require_non_viewer)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> IngestionRunResponse:
    """Resume a failed or cancelled ingestion run from incomplete stages."""
    run = (
        await db.execute(
            select(IngestionRun).where(
                IngestionRun.id == run_id, IngestionRun.project_id == project.id
            )
        )
    ).scalar_one_or_none()
    if run is None:
        raise AppError(status_code=404, title="Ingestion Run Not Found", detail="Run not found.")
    if run.status not in {"failed", "cancelled"}:
        raise AppError(
            status_code=400,
            title="Cannot Retry Run",
            detail=f"Ingestion run is currently '{run.status}' and cannot be retried.",
        )

    run.status = "queued"
    run.cancel_requested = False
    run.error_message = None
    project.status = "queued"
    await db.commit()

    arq_pool = getattr(request.app.state, "arq_pool", None)
    if arq_pool is not None:
        await arq_pool.enqueue_job("run_ingestion_job", str(run.id))
    return await _load_run_with_stages(db, project.id, run.id)


@router.get("/ingestions/{run_id}/events")
async def stream_ingestion_events(
    run_id: UUID,
    project: Annotated[Project, Depends(get_authorized_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> StreamingResponse:
    """Stream live ingestion stage progress via Server-Sent Events (SSE)."""
    _ = settings
    project_id = project.id
    initial = await _load_run_with_stages(db, project_id, run_id)
    # Release the request-scoped DB connection immediately before entering the SSE stream.
    await db.rollback()
    await db.close()

    async def event_generator() -> AsyncIterator[str]:
        last_snap = json.dumps({"type": "snapshot", "run": initial.model_dump(mode="json")})
        yield f"data: {last_snap}\n\n"
        if initial.status in {"completed", "failed", "cancelled"}:
            return

        factory = get_session_factory()
        ticks_since_emit = 0
        for _ in range(1800):
            await asyncio.sleep(2.0)
            async with factory() as poll_db:
                try:
                    current = await _load_run_with_stages(poll_db, project_id, run_id)
                finally:
                    await poll_db.close()
            curr_snap = json.dumps({"type": "snapshot", "run": current.model_dump(mode="json")})
            if curr_snap != last_snap:
                last_snap = curr_snap
                ticks_since_emit = 0
                yield f"data: {curr_snap}\n\n"
            else:
                ticks_since_emit += 1
                if ticks_since_emit >= 7:
                    ticks_since_emit = 0
                    yield ": keepalive\n\n"
            if current.status in {"completed", "failed", "cancelled"}:
                return

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/files/content")
async def get_source_file_content(
    project: Annotated[Project, Depends(get_authorized_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    path: str = Query(min_length=1, max_length=1024),
) -> dict[str, object]:
    """Return read-only source file contents at the analyzed commit for the evidence viewer."""
    sf = (
        await db.execute(
            select(SourceFile).where(
                SourceFile.project_id == project.id,
                SourceFile.path == path,
            )
        )
    ).scalar_one_or_none()
    if sf is None:
        raise AppError(
            status_code=404, title="Source File Not Found", detail=f"File '{path}' not found."
        )
    return {
        "path": sf.path,
        "language": sf.language,
        "framework": sf.framework,
        "module_name": sf.module_name,
        "line_count": sf.line_count,
        "commit_sha": project.analyzed_commit_sha,
        "content": sf.content,
    }
