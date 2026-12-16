"""Knowledge explorer and project functional brief endpoints."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.summary_verifier import build_and_save_project_plain_summary
from app.api.deps import (
    get_authorized_project,
    get_db,
    get_rate_limiter,
    get_settings_dep,
    require_non_viewer,
)
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.rate_limit import RateLimiter
from app.db.models import GraphEdge, KnowledgeEvidence, KnowledgeItem, Project, SourceFile, User
from app.llm.factory import resolve_providers_for_scope
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/projects/{project_id}", tags=["Knowledge Explorer"])


@router.get("/brief")
async def get_project_brief(
    project: Annotated[Project, Depends(get_authorized_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Return the functional project brief along with module and evidence links."""
    items = (
        (
            await db.execute(
                select(KnowledgeItem)
                .where(KnowledgeItem.project_id == project.id)
                .order_by(KnowledgeItem.item_type.asc())
            )
        )
        .scalars()
        .all()
    )
    evidences = (
        (
            await db.execute(
                select(KnowledgeEvidence).where(KnowledgeEvidence.project_id == project.id)
            )
        )
        .scalars()
        .all()
    )
    ev_by_item: dict[Any, list[dict[str, Any]]] = {}
    for ev in evidences:
        ev_by_item.setdefault(ev.knowledge_item_id, []).append(
            {
                "file_path": ev.file_path,
                "symbol_name": ev.symbol_name,
                "line_start": ev.line_start,
                "line_end": ev.line_end,
                "snippet": ev.snippet,
            }
        )

    modules = [
        {"title": i.title, "summary": i.summary, "evidence": ev_by_item.get(i.id, [])}
        for i in items
        if i.item_type == "Module"
    ]
    roles = [
        {
            "title": i.title,
            "summary": i.summary,
            "module": i.module_name,
            "evidence": ev_by_item.get(i.id, []),
        }
        for i in items
        if i.item_type in {"Role", "Permission"}
    ]
    rules = [
        {
            "title": i.title,
            "summary": i.summary,
            "module": i.module_name,
            "evidence": ev_by_item.get(i.id, []),
        }
        for i in items
        if i.item_type in {"BusinessRule", "Validation"}
    ]
    entities = [
        {
            "title": i.title,
            "summary": i.summary,
            "module": i.module_name,
            "metadata": i.metadata_json,
            "evidence": ev_by_item.get(i.id, []),
        }
        for i in items
        if i.item_type == "Entity"
    ]
    integrations = [
        {
            "title": i.title,
            "summary": i.summary,
            "module": i.module_name,
            "evidence": ev_by_item.get(i.id, []),
        }
        for i in items
        if i.item_type == "Integration"
    ]

    workflows = [
        {
            "title": i.title,
            "summary": i.summary,
            "module": i.module_name,
            "evidence": ev_by_item.get(i.id, []),
        }
        for i in items
        if i.item_type == "Workflow"
    ]

    dep_edges = (
        await db.execute(
            select(GraphEdge, SourceFile.path)
            .outerjoin(SourceFile, GraphEdge.evidence_file_id == SourceFile.id)
            .where(
                GraphEdge.project_id == project.id,
                GraphEdge.edge_type.in_(
                    ["module_depends_on", "handler_to_service", "ui_component_to_api_call"]
                ),
            )
            .limit(25)
        )
    ).all()
    dependencies = [
        {
            "source": e.source_label,
            "target": e.target_label,
            "relationship": e.edge_type,
            "evidence": [
                {
                    "file_path": fpath,
                    "line_start": e.line_start or 1,
                    "line_end": e.line_end or 1,
                    "snippet": f"{e.source_label} -> {e.target_label}",
                }
            ]
            if fpath
            else [],
        }
        for e, fpath in dep_edges
    ]

    brief = dict(project.brief_json or {})
    return {
        "project_id": str(project.id),
        "project_name": project.name,
        "status": project.status,
        "analyzed_commit_sha": project.analyzed_commit_sha,
        "analyzed_at": project.analyzed_at.isoformat() if project.analyzed_at else None,
        "brief": brief,
        "modules": modules,
        "workflows": workflows,
        "roles": roles,
        "rules": rules,
        "entities": entities,
        "integrations": integrations,
        "dependencies": dependencies,
    }


@router.post("/brief/regenerate")
async def regenerate_project_brief(
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(require_non_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> dict[str, Any]:
    """Regenerate the plain-language functional summary from existing analyzed knowledge."""
    await limiter.check(f"brief-regen:{current_user.id}:{project.id}", limit=10, window_seconds=60)
    if project.status != "ready":
        raise AppError(
            status_code=409,
            title="Project Not Ready",
            detail="Run repository ingestion before regenerating the project summary.",
        )

    llm, _, _ = await resolve_providers_for_scope(
        db,
        settings=settings,
        organization_id=project.organization_id,
        project_id=project.id,
    )
    plain_summary = await build_and_save_project_plain_summary(
        db,
        project=project,
        llm=llm,
        settings=settings,
        user_id=current_user.id,
    )
    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        project_id=project.id,
        actor_user_id=current_user.id,
        action="project.brief_regenerated",
        target_type="project",
        target_id=str(project.id),
        details={"overview_count": len(plain_summary.overview)},
    )
    await db.commit()
    return await get_project_brief(project=project, db=db)


@router.get("/knowledge")
async def search_knowledge_items(
    project: Annotated[Project, Depends(get_authorized_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    item_type: str | None = Query(default=None),
    module: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Browse, search, and filter extracted functional knowledge items with evidence."""
    filters: list[Any] = [KnowledgeItem.project_id == project.id]
    if item_type:
        if item_type == "Role":
            filters.append(KnowledgeItem.item_type.in_(["Role", "Permission"]))
        elif item_type == "BusinessRule":
            filters.append(KnowledgeItem.item_type.in_(["BusinessRule", "Validation"]))
        else:
            filters.append(KnowledgeItem.item_type == item_type)
    if module:
        filters.append(KnowledgeItem.module_name == module)
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(KnowledgeItem.title.ilike(pattern), KnowledgeItem.summary.ilike(pattern))
        )

    rows = (
        (
            await db.execute(
                select(KnowledgeItem)
                .where(*filters)
                .order_by(KnowledgeItem.item_type.asc(), KnowledgeItem.title.asc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    item_ids = [r.id for r in rows]
    evidences = (
        (
            await db.execute(
                select(KnowledgeEvidence).where(
                    KnowledgeEvidence.project_id == project.id,
                    KnowledgeEvidence.knowledge_item_id.in_(item_ids),
                )
            )
        )
        .scalars()
        .all()
        if item_ids
        else []
    )
    ev_by_item: dict[Any, list[dict[str, Any]]] = {}
    for ev in evidences:
        ev_by_item.setdefault(ev.knowledge_item_id, []).append(
            {
                "file_path": ev.file_path,
                "symbol_name": ev.symbol_name,
                "line_start": ev.line_start,
                "line_end": ev.line_end,
                "snippet": ev.snippet,
            }
        )

    return {
        "items": [
            {
                "id": str(r.id),
                "item_type": r.item_type,
                "title": r.title,
                "module_name": r.module_name,
                "summary": r.summary,
                "confidence": r.confidence,
                "is_fallback": r.is_fallback,
                "metadata": r.metadata_json,
                "evidence": ev_by_item.get(r.id, []),
            }
            for r in rows
        ],
        "limit": limit,
        "offset": offset,
    }


@router.get("/graph")
async def get_module_dependency_graph(
    project: Annotated[Project, Depends(get_authorized_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    level: str = Query(default="module", pattern="^(module|all)$"),
) -> dict[str, Any]:
    """Return nodes and edges for the interactive React Flow dependency graph."""
    filters: list[Any] = [GraphEdge.project_id == project.id]
    if level == "module":
        filters.append(
            GraphEdge.edge_type.in_(
                [
                    "module_depends_on",
                    "route_to_handler",
                    "ui_component_to_api_call",
                    "service_to_entity",
                ]
            )
        )

    edges = (await db.execute(select(GraphEdge).where(*filters).limit(300))).scalars().all()
    nodes_map: dict[str, dict[str, Any]] = {}
    edge_list: list[dict[str, Any]] = []

    for e in edges:
        if e.source_node_id not in nodes_map:
            nodes_map[e.source_node_id] = {
                "id": e.source_node_id,
                "type": e.source_node_type,
                "label": e.source_label,
            }
        if e.target_node_id not in nodes_map:
            nodes_map[e.target_node_id] = {
                "id": e.target_node_id,
                "type": e.target_node_type,
                "label": e.target_label,
            }
        edge_list.append(
            {
                "id": str(e.id),
                "source": e.source_node_id,
                "target": e.target_node_id,
                "edge_type": e.edge_type,
                "confidence": e.confidence,
            }
        )

    module_names = (
        (
            await db.execute(
                select(KnowledgeItem.module_name)
                .where(KnowledgeItem.project_id == project.id)
                .distinct()
            )
        )
        .scalars()
        .all()
    )

    return {
        "nodes": list(nodes_map.values()),
        "edges": edge_list,
        "modules": sorted({m for m in module_names if m}),
    }
