"""Builds the Postgres adjacency graph and provides recursive CTE path traversal."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.models import ParsedFileResult
from app.core.logging import get_logger
from app.db.models import GraphEdge, SourceFile

logger = get_logger(__name__)


@dataclass(frozen=True)
class GraphBuildResult:
    """Result counts from building project dependency edges."""

    inserted: int
    skipped: int


@dataclass(frozen=True)
class GraphNeighbor:
    source_node_id: str
    target_node_id: str
    target_node_type: str
    target_label: str
    edge_type: str
    depth: int
    confidence: float


async def build_project_graph(
    db: AsyncSession,
    *,
    project_id: UUID,
    parsed_files: list[tuple[UUID, ParsedFileResult]],
) -> GraphBuildResult:
    """Replace graph_edges for project_id from parsed files, filtering orphaned file refs."""
    await db.execute(delete(GraphEdge).where(GraphEdge.project_id == project_id))

    # Index symbols, entities, and routes across the project to resolve cross-file edges
    symbol_to_file: dict[str, tuple[UUID, str, str, int, int]] = {}
    entity_names: dict[str, tuple[UUID, str, int, int]] = {}
    route_by_path: dict[str, tuple[UUID, str, str]] = {}

    for file_id, parsed in parsed_files:
        for sym in parsed.symbols:
            symbol_to_file[sym.name] = (
                file_id,
                parsed.file_path,
                parsed.module_name,
                sym.line_start,
                sym.line_end,
            )
            symbol_to_file[sym.qualified_name] = (
                file_id,
                parsed.file_path,
                parsed.module_name,
                sym.line_start,
                sym.line_end,
            )
        for ent in parsed.entities:
            entity_names[ent.name] = (file_id, parsed.file_path, ent.line_start, ent.line_end)
        for route in parsed.routes:
            route_node = f"route:{route.method} {route.path}"
            route_by_path[route.path] = (file_id, route_node, route.handler_name)

    edges: list[GraphEdge] = []
    seen: set[tuple[str, str, str]] = set()

    def add_edge(
        *,
        src_id: str,
        src_type: str,
        src_label: str,
        tgt_id: str,
        tgt_type: str,
        tgt_label: str,
        edge_type: str,
        confidence: float,
        evidence_file_id: UUID | None,
        line_start: int | None,
        line_end: int | None,
    ) -> None:
        key = (src_id, tgt_id, edge_type)
        if key in seen or src_id == tgt_id:
            return
        seen.add(key)
        edges.append(
            GraphEdge(
                project_id=project_id,
                source_node_id=src_id,
                source_node_type=src_type,
                source_label=src_label[:256],
                target_node_id=tgt_id,
                target_node_type=tgt_type,
                target_label=tgt_label[:256],
                edge_type=edge_type,
                confidence=confidence,
                evidence_file_id=evidence_file_id,
                line_start=line_start,
                line_end=line_end,
            )
        )

    for file_id, parsed in parsed_files:
        file_node = f"file:{parsed.file_path}"
        mod_node = f"module:{parsed.module_name}"

        add_edge(
            src_id=mod_node,
            src_type="module",
            src_label=parsed.module_name,
            tgt_id=file_node,
            tgt_type="file",
            tgt_label=parsed.file_path,
            edge_type="contains_file",
            confidence=1.0,
            evidence_file_id=file_id,
            line_start=1,
            line_end=1,
        )

        for imp in parsed.imports:
            imp_clean = imp.replace(".", "/")
            matched_target: ParsedFileResult | None = None
            for _, candidate in parsed_files:
                cand_no_ext = candidate.file_path.rsplit(".", 1)[0]
                if cand_no_ext.endswith(imp_clean) or imp_clean in cand_no_ext:
                    matched_target = candidate
                    break
            if matched_target is not None:
                add_edge(
                    src_id=file_node,
                    src_type="file",
                    src_label=parsed.file_path,
                    tgt_id=f"file:{matched_target.file_path}",
                    tgt_type="file",
                    tgt_label=matched_target.file_path,
                    edge_type="imports",
                    confidence=0.95,
                    evidence_file_id=file_id,
                    line_start=1,
                    line_end=20,
                )
                if parsed.module_name != matched_target.module_name:
                    add_edge(
                        src_id=mod_node,
                        src_type="module",
                        src_label=parsed.module_name,
                        tgt_id=f"module:{matched_target.module_name}",
                        tgt_type="module",
                        tgt_label=matched_target.module_name,
                        edge_type="module_depends_on",
                        confidence=0.95,
                        evidence_file_id=file_id,
                        line_start=1,
                        line_end=20,
                    )

        for route in parsed.routes:
            route_id = f"route:{route.method} {route.path}"
            handler_id = f"symbol:{parsed.file_path}:{route.handler_name}"
            add_edge(
                src_id=route_id,
                src_type="route",
                src_label=f"{route.method} {route.path}",
                tgt_id=handler_id,
                tgt_type="symbol",
                tgt_label=route.handler_name,
                edge_type="route_to_handler",
                confidence=1.0,
                evidence_file_id=file_id,
                line_start=route.line_start,
                line_end=route.line_end,
            )

        for guard in parsed.permission_guards:
            guard_id = f"guard:{guard.guard_name}"
            target_id = f"symbol:{parsed.file_path}:{guard.target_symbol}"
            add_edge(
                src_id=guard_id,
                src_type="guard",
                src_label=guard.guard_name,
                tgt_id=target_id,
                tgt_type="symbol",
                tgt_label=guard.target_symbol,
                edge_type="permission_guard_applies_to",
                confidence=0.95,
                evidence_file_id=file_id,
                line_start=guard.line_start,
                line_end=guard.line_end,
            )

        for ui_call in parsed.ui_api_calls:
            ui_id = f"ui:{parsed.file_path}:{ui_call.component_name}"
            normalized_ep = re_normalize_endpoint(ui_call.endpoint_path)
            matched_route = None
            for rpath, rinfo in route_by_path.items():
                if normalized_ep == rpath or normalized_ep.endswith(rpath):
                    matched_route = rinfo
                    break
            target_id = (
                matched_route[1]
                if matched_route
                else f"route:{ui_call.http_method} {normalized_ep}"
            )
            add_edge(
                src_id=ui_id,
                src_type="ui_component",
                src_label=ui_call.component_name,
                tgt_id=target_id,
                tgt_type="route",
                tgt_label=f"{ui_call.http_method} {normalized_ep}",
                edge_type="ui_component_to_api_call",
                confidence=0.9 if matched_route else 0.7,
                evidence_file_id=file_id,
                line_start=ui_call.line_start,
                line_end=ui_call.line_end,
            )

        for sym in parsed.symbols:
            src_sym_id = f"symbol:{parsed.file_path}:{sym.qualified_name}"
            for callee in sym.calls:
                if callee in symbol_to_file:
                    tgt_fid, tgt_fpath, _, l1, l2 = symbol_to_file[callee]
                    edge_kind = "handler_to_service" if "service" in tgt_fpath.lower() else "calls"
                    add_edge(
                        src_id=src_sym_id,
                        src_type="symbol",
                        src_label=sym.qualified_name,
                        tgt_id=f"symbol:{tgt_fpath}:{callee}",
                        tgt_type="symbol",
                        tgt_label=callee,
                        edge_type=edge_kind,
                        confidence=0.85,
                        evidence_file_id=file_id,
                        line_start=sym.line_start,
                        line_end=sym.line_end,
                    )
                elif callee in entity_names:
                    _, ent_fpath, _, _ = entity_names[callee]
                    add_edge(
                        src_id=src_sym_id,
                        src_type="symbol",
                        src_label=sym.qualified_name,
                        tgt_id=f"entity:{ent_fpath}:{callee}",
                        tgt_type="entity",
                        tgt_label=callee,
                        edge_type="service_to_entity",
                        confidence=0.85,
                        evidence_file_id=file_id,
                        line_start=sym.line_start,
                        line_end=sym.line_end,
                    )

        for ent in parsed.entities:
            ent_id = f"entity:{parsed.file_path}:{ent.name}"
            for rel_text in ent.relationships:
                for other_name, (_, other_fpath, _, _) in entity_names.items():
                    if other_name != ent.name and other_name in rel_text:
                        add_edge(
                            src_id=ent_id,
                            src_type="entity",
                            src_label=ent.name,
                            tgt_id=f"entity:{other_fpath}:{other_name}",
                            tgt_type="entity",
                            tgt_label=other_name,
                            edge_type="entity_relationship",
                            confidence=0.85,
                            evidence_file_id=file_id,
                            line_start=ent.line_start,
                            line_end=ent.line_end,
                        )

    valid_file_ids: set[UUID] = set(
        (await db.execute(select(SourceFile.id).where(SourceFile.project_id == project_id)))
        .scalars()
        .all()
    )
    filtered_edges: list[GraphEdge] = []
    skipped = 0
    for edge in edges:
        if edge.evidence_file_id is not None and edge.evidence_file_id not in valid_file_ids:
            skipped += 1
            continue
        filtered_edges.append(edge)

    if skipped:
        logger.warning(
            "graph_edges_filtered_missing_source_files",
            project_id=str(project_id),
            skipped=skipped,
        )

    inserted = 0
    if filtered_edges:
        try:
            async with db.begin_nested():
                db.add_all(filtered_edges)
                await db.flush()
            inserted = len(filtered_edges)
        except IntegrityError as exc:
            logger.warning(
                "graph_edges_bulk_insert_integrity_error",
                project_id=str(project_id),
                error=str(exc)[:200],
            )
            for edge in filtered_edges:
                try:
                    async with db.begin_nested():
                        db.add(edge)
                        await db.flush()
                    inserted += 1
                except IntegrityError:
                    skipped += 1

    return GraphBuildResult(inserted=inserted, skipped=skipped)


def re_normalize_endpoint(endpoint: str) -> str:
    """Normalize template literals like /erp/v1/sales-orders/${orderId}/submit."""
    import re

    cleaned = re.sub(r"\$\{[^}]+\}", "{param}", endpoint)
    return cleaned.split("?")[0]


async def get_callees_recursive(
    db: AsyncSession,
    *,
    project_id: UUID,
    start_node_id: str,
    max_depth: int = 3,
) -> list[GraphNeighbor]:
    """Traverse downstream callees/dependencies using a bounded recursive CTE."""
    sql = text(
        """
        WITH RECURSIVE walk AS (
            SELECT
                source_node_id,
                target_node_id,
                target_node_type,
                target_label,
                edge_type,
                confidence,
                1 AS depth
            FROM graph_edges
            WHERE project_id = :project_id
              AND (source_node_id = :start_node OR source_label = :start_node)
            UNION ALL
            SELECT
                g.source_node_id,
                g.target_node_id,
                g.target_node_type,
                g.target_label,
                g.edge_type,
                g.confidence,
                w.depth + 1 AS depth
            FROM graph_edges g
            JOIN walk w ON g.source_node_id = w.target_node_id
            WHERE g.project_id = :project_id
              AND w.depth < :max_depth
        )
        SELECT DISTINCT
            source_node_id, target_node_id, target_node_type, target_label,
            edge_type, depth, confidence
        FROM walk
        ORDER BY depth ASC
        LIMIT 100
        """
    )
    pid_param: Any = (
        project_id.hex if (db.bind and db.bind.dialect.name == "sqlite") else project_id
    )
    rows: Any = (
        await db.execute(
            sql,
            {
                "project_id": pid_param,
                "start_node": start_node_id,
                "max_depth": max_depth,
            },
        )
    ).all()
    return [
        GraphNeighbor(
            source_node_id=row[0],
            target_node_id=row[1],
            target_node_type=row[2],
            target_label=row[3],
            edge_type=row[4],
            depth=int(row[5]),
            confidence=float(row[6]),
        )
        for row in rows
    ]


async def get_callers_recursive(
    db: AsyncSession,
    *,
    project_id: UUID,
    target_node_id: str,
    max_depth: int = 3,
) -> list[GraphNeighbor]:
    """Traverse upstream callers/dependents using a bounded recursive CTE."""
    sql = text(
        """
        WITH RECURSIVE walk AS (
            SELECT
                source_node_id,
                target_node_id,
                source_node_type,
                source_label,
                edge_type,
                confidence,
                1 AS depth
            FROM graph_edges
            WHERE project_id = :project_id
              AND (target_node_id = :target_node OR target_label = :target_node)
            UNION ALL
            SELECT
                g.source_node_id,
                g.target_node_id,
                g.source_node_type,
                g.source_label,
                g.edge_type,
                g.confidence,
                w.depth + 1 AS depth
            FROM graph_edges g
            JOIN walk w ON g.target_node_id = w.source_node_id
            WHERE g.project_id = :project_id
              AND w.depth < :max_depth
        )
        SELECT DISTINCT
            source_node_id, target_node_id, source_node_type, source_label,
            edge_type, depth, confidence
        FROM walk
        ORDER BY depth ASC
        LIMIT 100
        """
    )
    pid_param: Any = (
        project_id.hex if (db.bind and db.bind.dialect.name == "sqlite") else project_id
    )
    rows: Any = (
        await db.execute(
            sql,
            {
                "project_id": pid_param,
                "target_node": target_node_id,
                "max_depth": max_depth,
            },
        )
    ).all()
    return [
        GraphNeighbor(
            source_node_id=row[0],
            target_node_id=row[1],
            target_node_type=row[2],
            target_label=row[3],
            edge_type=row[4],
            depth=int(row[5]),
            confidence=float(row[6]),
        )
        for row in rows
    ]
