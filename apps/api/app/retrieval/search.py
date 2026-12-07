"""Hybrid retrieval (vector + FTS + RRF) and bounded read-only agent tools."""

import math
import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.graph_builder import (
    GraphNeighbor,
    get_callees_recursive,
    get_callers_recursive,
)
from app.db.models import Chunk, GraphEdge, KnowledgeEvidence, KnowledgeItem, SourceFile, Symbol
from app.llm.base import EmbeddingProvider


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: UUID
    file_path: str
    symbol_name: str | None
    line_start: int
    line_end: int
    content: str
    rrf_score: float


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


async def hybrid_search_chunks(
    db: AsyncSession,
    *,
    project_id: UUID,
    query: str,
    embedder: EmbeddingProvider,
    top_k: int = 10,
) -> list[RetrievedChunk]:
    """Perform tenant-isolated hybrid retrieval (pgvector + FTS) fused with RRF."""
    query_vec = (await embedder.embed_texts([query]))[0]
    dialect = db.bind.dialect.name if db.bind else "sqlite"

    vector_ranked: list[tuple[UUID, float]] = []
    fts_ranked: list[tuple[UUID, float]] = []

    if dialect == "postgresql":
        vec_sql = text(
            """
            SELECT id, 1 - (embedding <=> CAST(:qvec AS vector)) AS sim
            FROM chunks
            WHERE project_id = :pid AND embedding IS NOT NULL
            ORDER BY embedding <=> CAST(:qvec AS vector)
            LIMIT :lim
            """
        )
        vec_rows = (
            await db.execute(vec_sql, {"pid": project_id, "qvec": str(query_vec), "lim": top_k * 3})
        ).all()
        vector_ranked = [(row[0], float(row[1])) for row in vec_rows]

        fts_sql = text(
            """
            SELECT id, ts_rank_cd(search_tsv, plainto_tsquery('english', :q)) AS rank
            FROM chunks
            WHERE project_id = :pid
              AND search_tsv @@ plainto_tsquery('english', :q)
            ORDER BY rank DESC
            LIMIT :lim
            """
        )
        fts_rows = (
            await db.execute(fts_sql, {"pid": project_id, "q": query, "lim": top_k * 3})
        ).all()
        fts_ranked = [(row[0], float(row[1])) for row in fts_rows]
        all_rows = (
            (await db.execute(select(Chunk).where(Chunk.project_id == project_id))).scalars().all()
        )
        chunks_by_id = {c.id: c for c in all_rows}
    else:
        # Dialect-safe fallback for SQLite unit/integration tests
        all_rows = (
            (await db.execute(select(Chunk).where(Chunk.project_id == project_id))).scalars().all()
        )
        chunks_by_id = {c.id: c for c in all_rows}
        q_terms = {t for t in re.findall(r"[a-zA-Z0-9_]{2,}", query.lower())}

        vec_scored: list[tuple[UUID, float]] = []
        fts_scored: list[tuple[UUID, float]] = []
        for c in all_rows:
            if isinstance(c.embedding, list):
                sim = _cosine_similarity(query_vec, [float(x) for x in c.embedding])
                if sim > 0.05:
                    vec_scored.append((c.id, sim))
            haystack = f"{c.file_path} {c.symbol_name or ''} {c.content}".lower()
            hits = sum(1 for term in q_terms if term in haystack)
            if hits > 0:
                fts_scored.append((c.id, float(hits)))
        vec_scored.sort(key=lambda x: x[1], reverse=True)
        fts_scored.sort(key=lambda x: x[1], reverse=True)
        vector_ranked = vec_scored[: top_k * 3]
        fts_ranked = fts_scored[: top_k * 3]

    # Reciprocal Rank Fusion (k = 60)
    k_rrf = 60.0
    fused_scores: dict[UUID, float] = {}
    for rank, (cid, _) in enumerate(vector_ranked, start=1):
        fused_scores[cid] = fused_scores.get(cid, 0.0) + (1.0 / (k_rrf + rank))
    for rank, (cid, _) in enumerate(fts_ranked, start=1):
        fused_scores[cid] = fused_scores.get(cid, 0.0) + (1.0 / (k_rrf + rank))

    sorted_ids = sorted(fused_scores.items(), key=lambda item: item[1], reverse=True)[:top_k]
    results: list[RetrievedChunk] = []
    for cid, score in sorted_ids:
        chunk = chunks_by_id.get(cid)
        if chunk is not None:
            results.append(
                RetrievedChunk(
                    chunk_id=chunk.id,
                    file_path=chunk.file_path,
                    symbol_name=chunk.symbol_name,
                    line_start=chunk.line_start,
                    line_end=chunk.line_end,
                    content=chunk.content,
                    rrf_score=round(score, 6),
                )
            )
    return results


class ReadOnlyProjectToolbox:
    """Bounded read-only retrieval tools scoped strictly to a single project_id."""

    def __init__(self, db: AsyncSession, project_id: UUID, embedder: EmbeddingProvider) -> None:
        self._db = db
        self._project_id = project_id
        self._embedder = embedder

    async def search_code(self, query: str, top_k: int = 8) -> list[RetrievedChunk]:
        return await hybrid_search_chunks(
            self._db, project_id=self._project_id, query=query, embedder=self._embedder, top_k=top_k
        )

    async def get_symbol(self, name: str) -> list[dict[str, Any]]:
        rows = (
            await self._db.execute(
                select(Symbol, SourceFile.path)
                .join(SourceFile, Symbol.source_file_id == SourceFile.id)
                .where(
                    Symbol.project_id == self._project_id,
                    Symbol.name.ilike(f"%{name}%"),
                )
                .limit(10)
            )
        ).all()
        return [
            {
                "name": sym.name,
                "qualified_name": sym.qualified_name,
                "kind": sym.kind,
                "file_path": fpath,
                "line_start": sym.line_start,
                "line_end": sym.line_end,
                "signature": sym.signature,
            }
            for sym, fpath in rows
        ]

    async def get_callers(self, symbol_or_node: str) -> list[GraphNeighbor]:
        return await get_callers_recursive(
            self._db, project_id=self._project_id, target_node_id=symbol_or_node, max_depth=3
        )

    async def get_callees(self, symbol_or_node: str) -> list[GraphNeighbor]:
        return await get_callees_recursive(
            self._db, project_id=self._project_id, start_node_id=symbol_or_node, max_depth=3
        )

    async def get_entity(self, name: str) -> list[dict[str, Any]]:
        rows = (
            (
                await self._db.execute(
                    select(KnowledgeItem).where(
                        KnowledgeItem.project_id == self._project_id,
                        KnowledgeItem.item_type == "Entity",
                        KnowledgeItem.title.ilike(f"%{name}%"),
                    )
                )
            )
            .scalars()
            .all()
        )
        return [
            {
                "title": r.title,
                "module": r.module_name,
                "summary": r.summary,
                "metadata": r.metadata_json,
            }
            for r in rows
        ]

    async def list_routes(self) -> list[dict[str, Any]]:
        edges = (
            (
                await self._db.execute(
                    select(GraphEdge).where(
                        GraphEdge.project_id == self._project_id,
                        GraphEdge.edge_type == "route_to_handler",
                    )
                )
            )
            .scalars()
            .all()
        )
        return [
            {
                "route": e.source_label,
                "handler": e.target_label,
                "line_start": e.line_start,
                "line_end": e.line_end,
            }
            for e in edges
        ]

    async def get_knowledge_items(self, item_type: str | None = None) -> list[dict[str, Any]]:
        filters: list[Any] = [KnowledgeItem.project_id == self._project_id]
        if item_type:
            filters.append(KnowledgeItem.item_type == item_type)
        items = (
            (await self._db.execute(select(KnowledgeItem).where(*filters).limit(40)))
            .scalars()
            .all()
        )
        evidences = (
            (
                await self._db.execute(
                    select(KnowledgeEvidence).where(
                        KnowledgeEvidence.project_id == self._project_id,
                        KnowledgeEvidence.knowledge_item_id.in_([i.id for i in items]),
                    )
                )
            )
            .scalars()
            .all()
        )
        ev_by_item: dict[UUID, list[KnowledgeEvidence]] = {}
        for ev in evidences:
            ev_by_item.setdefault(ev.knowledge_item_id, []).append(ev)
        return [
            {
                "item_type": it.item_type,
                "title": it.title,
                "module": it.module_name,
                "summary": it.summary,
                "evidence": [
                    {
                        "file_path": ev.file_path,
                        "line_start": ev.line_start,
                        "line_end": ev.line_end,
                        "snippet": ev.snippet,
                    }
                    for ev in ev_by_item.get(it.id, [])
                ],
            }
            for it in items
        ]

    async def read_file_range(self, file_path: str, line_start: int, line_end: int) -> str | None:
        sf = (
            await self._db.execute(
                select(SourceFile).where(
                    SourceFile.project_id == self._project_id,
                    SourceFile.path == file_path,
                )
            )
        ).scalar_one_or_none()
        if sf is None:
            return None
        lines = sf.content.splitlines()
        s = max(1, line_start)
        e = min(len(lines), max(s, line_end))
        return "\n".join(f"{idx}: {lines[idx - 1]}" for idx in range(s, e + 1))
