"""Documentation generation, history, and DOCX/PDF download routes."""

import re
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_authorized_project,
    get_current_user,
    get_db,
    get_rate_limiter,
    get_settings_dep,
    require_non_viewer,
)
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.rate_limit import RateLimiter
from app.db.models import GeneratedDocument, Project, User
from app.docs_gen.model import DocumentTemplate
from app.docs_gen.service import TEMPLATE_LABELS, process_document_generation_job
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["Documentation"])

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class GenerateDocumentRequest(BaseModel):
    template: DocumentTemplate = "functional_help_guide"
    prompt: str = Field(min_length=3, max_length=1500)
    title: str | None = Field(default=None, max_length=256)


def _serialize_doc(doc: GeneratedDocument) -> dict[str, object]:
    return {
        "id": str(doc.id),
        "project_id": str(doc.project_id),
        "title": doc.title,
        "template": doc.template,
        "prompt": doc.prompt,
        "commit_sha": doc.commit_sha,
        "llm_provider": doc.llm_provider,
        "llm_model": doc.llm_model,
        "status": doc.status,
        "error_message": doc.error_message,
        "created_at": doc.created_at.isoformat(),
    }


@router.get("")
async def list_generated_documents(
    project: Annotated[Project, Depends(get_authorized_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[dict[str, object]]:
    """List generated documents for an authorized project."""
    rows = (
        (
            await db.execute(
                select(GeneratedDocument)
                .where(GeneratedDocument.project_id == project.id)
                .order_by(GeneratedDocument.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [_serialize_doc(r) for r in rows]


@router.post("", status_code=202)
async def create_generated_document(
    payload: GenerateDocumentRequest,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(require_non_viewer)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, object]:
    """Queue (or run inline when no Arq worker is configured) DOCX + PDF generation."""
    await limiter.check(f"docgen:{current_user.id}:{project.id}", limit=10, window_seconds=300)
    if project.status != "ready":
        raise AppError(
            status_code=409,
            title="Project Not Ready",
            detail="Run repository ingestion before generating documentation.",
        )

    if idempotency_key:
        existing = (
            await db.execute(
                select(GeneratedDocument).where(
                    GeneratedDocument.project_id == project.id,
                    GeneratedDocument.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return _serialize_doc(existing)

    doc_title = (payload.title or f"{project.name} - {TEMPLATE_LABELS[payload.template]}").strip()
    doc_row = GeneratedDocument(
        project_id=project.id,
        requested_by_user_id=current_user.id,
        title=doc_title[:256],
        template=payload.template,
        prompt=payload.prompt.strip(),
        commit_sha=project.analyzed_commit_sha or "unknown",
        status="queued",
        idempotency_key=idempotency_key,
    )
    db.add(doc_row)
    await db.flush()
    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        project_id=project.id,
        actor_user_id=current_user.id,
        action="document.generation_requested",
        target_type="generated_document",
        target_id=str(doc_row.id),
        details={"template": payload.template},
    )
    await db.commit()
    await db.refresh(doc_row)

    arq_pool = getattr(request.app.state, "arq_pool", None)
    if arq_pool is not None:
        await arq_pool.enqueue_job("run_document_generation_job", str(doc_row.id))
    else:
        await process_document_generation_job(db, document_id=doc_row.id, settings=settings)
        await db.refresh(doc_row)

    return _serialize_doc(doc_row)


@router.get("/{document_id}/download")
async def download_generated_document(
    document_id: UUID,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    file_format: Literal["docx", "pdf"] = Query(alias="format"),
) -> FileResponse:
    """Download a generated DOCX or PDF document with safe filename headers."""
    doc_row = (
        await db.execute(
            select(GeneratedDocument).where(
                GeneratedDocument.id == document_id,
                GeneratedDocument.project_id == project.id,
            )
        )
    ).scalar_one_or_none()
    if doc_row is None:
        raise AppError(status_code=404, title="Document Not Found", detail="Document not found.")
    if doc_row.status != "completed":
        raise AppError(
            status_code=409,
            title="Document Not Ready",
            detail=f"Document status is '{doc_row.status}'.",
        )

    raw_path = doc_row.docx_path if file_format == "docx" else doc_row.pdf_path
    if not raw_path:
        raise AppError(
            status_code=404, title="Artifact Missing", detail="Requested file format missing."
        )
    path = Path(raw_path)
    if not path.exists():
        raise AppError(
            status_code=404, title="Artifact Missing", detail="Generated file not found on disk."
        )

    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        project_id=project.id,
        actor_user_id=current_user.id,
        action="document.downloaded",
        target_type="generated_document",
        target_id=str(doc_row.id),
        details={"format": file_format},
    )
    await db.commit()

    safe_base = _SAFE_FILENAME_RE.sub("-", doc_row.title).strip("-") or "sourcewise-document"
    media_type = (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        if file_format == "docx"
        else "application/pdf"
    )
    return FileResponse(
        path=path,
        media_type=media_type,
        filename=f"{safe_base}.{file_format}",
    )
