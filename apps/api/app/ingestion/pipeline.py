"""Resumable, idempotent, cancellable 8-stage repository ingestion pipeline."""

import asyncio
import json
import random
import re
import time
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator
from redis.asyncio import Redis
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.extractors import parse_and_extract_file
from app.analysis.graph_builder import build_project_graph
from app.analysis.models import ParsedFileResult
from app.analysis.summary_verifier import (
    format_role_guard_title,
    generate_plain_language_summary,
    humanize_route_to_business_action,
    synthesize_module_user_description,
)
from app.analysis.ts_parser import detect_language
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import bind_contextvars, get_logger
from app.core.security import TokenEncryptor
from app.core.ssrf import validate_repo_url
from app.db.models import (
    Chunk,
    IngestionRun,
    IngestionStage,
    KnowledgeEvidence,
    KnowledgeItem,
    Project,
    RepoCredential,
    SourceFile,
    Symbol,
)
from app.ingestion.cloner import clone_repository_safely
from app.ingestion.file_filter import (
    FilterSummary,
    canonicalize_domain_module,
    filter_repository_files,
    is_doc_or_config_file,
)
from app.llm.base import (
    EmbeddingProvider,
    LLMProvider,
    LLMResult,
    active_model_for_provider,
    budget_prompt_segments,
    check_llm_budgets,
    complete_structured_with_repair,
    record_llm_usage,
)
from app.llm.factory import resolve_providers_for_scope
from app.llm.rate_limit import RateLimitWaitCallback
from app.prompts.v1 import (
    FILE_ENRICHMENT_SYSTEM,
    PROMPT_VERSION,
    wrap_untrusted_code,
)

logger = get_logger(__name__)

PIPELINE_STAGES: list[tuple[str, int]] = [
    ("validate_repo", 1),
    ("shallow_clone", 2),
    ("filter_files", 3),
    ("parse_ast", 4),
    ("build_graph", 5),
    ("llm_enrichment", 6),
    ("plain_language_summary", 7),
    ("embed_and_index", 8),
    ("mark_ready", 9),
]

ALLOWED_KNOWLEDGE_TYPES = {
    "Module",
    "BusinessRule",
    "Validation",
    "Workflow",
    "Role",
    "Permission",
    "Entity",
    "Integration",
    "ErrorScenario",
}
_WS_NORM_RE = re.compile(r"\s+")


def _normalize_ws(value: str) -> str:
    return _WS_NORM_RE.sub(" ", value).strip()


def validate_knowledge_item_evidence(
    item: "ExtractedKnowledgeDTO",
    source_file: SourceFile,
) -> bool:
    """Reject extracted items with invalid types, out-of-bounds ranges, or non-matching snippets."""
    if item.item_type not in ALLOWED_KNOWLEDGE_TYPES:
        return False
    if item.file_path != source_file.path:
        return False
    lines = source_file.content.splitlines()
    if item.line_start < 1 or item.line_end < item.line_start or item.line_end > len(lines):
        return False
    win_start = max(0, item.line_start - 2)
    win_end = min(len(lines), item.line_end + 1)
    window = _normalize_ws("\n".join(lines[win_start:win_end]))
    needle = _normalize_ws(item.snippet)
    return bool(needle and needle in window)


class ExtractedKnowledgeDTO(BaseModel):
    item_type: str
    title: str
    summary: str
    confidence: str = "medium"
    file_path: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    snippet: str = Field(min_length=1)

    @field_validator("confidence", mode="before")
    @classmethod
    def _coerce_confidence(cls, v: Any) -> str:
        if isinstance(v, (int, float)):
            score = float(v) / 100.0 if v > 1 else float(v)
            if score >= 0.8:
                return "high"
            if score >= 0.5:
                return "medium"
            return "low"
        if v is None or not str(v).strip():
            return "medium"
        return str(v).strip().lower()


class FileEnrichmentSchema(BaseModel):
    file_summary: str = "Summary unavailable"
    items: list[ExtractedKnowledgeDTO] = Field(default_factory=list)

    @field_validator("file_summary", mode="before")
    @classmethod
    def _default_empty_summary(cls, v: Any) -> str:
        if v is None or not str(v).strip():
            return "Summary unavailable"
        return str(v).strip()


class ProjectBriefSchema(BaseModel):
    purpose: str
    major_capabilities: list[str] = Field(default_factory=list)
    key_workflows: list[str] = Field(default_factory=list)
    roles_summary: list[str] = Field(default_factory=list)
    important_rules_summary: list[str] = Field(default_factory=list)
    integrations_summary: list[str] = Field(default_factory=list)
    data_model_overview: list[str] = Field(default_factory=list)


class IngestionCancelledError(Exception):
    """Raised when a user cancels an active ingestion run."""


async def _publish_progress(
    redis_client: Redis | None,
    run_id: UUID,
    payload: dict[str, Any],
) -> None:
    if redis_client is None:
        return
    try:
        await redis_client.publish(f"ingestion:run:{run_id}", json.dumps(payload))
    except Exception as exc:
        logger.warning("redis_progress_publish_failed", error=str(exc))


async def ensure_stages_initialized(
    db: AsyncSession, run: IngestionRun
) -> dict[str, IngestionStage]:
    """Create missing stage rows idempotently so runs can resume cleanly."""
    existing_rows = (
        (await db.execute(select(IngestionStage).where(IngestionStage.ingestion_run_id == run.id)))
        .scalars()
        .all()
    )
    by_name = {s.stage_name: s for s in existing_rows}
    for stage_name, order in PIPELINE_STAGES:
        if stage_name not in by_name:
            stage = IngestionStage(
                ingestion_run_id=run.id,
                project_id=run.project_id,
                stage_name=stage_name,
                stage_order=order,
                status="pending",
            )
            db.add(stage)
            by_name[stage_name] = stage
    await db.flush()
    return by_name


async def _check_not_cancelled(db: AsyncSession, run_id: UUID) -> None:
    row = (
        await db.execute(select(IngestionRun.cancel_requested).where(IngestionRun.id == run_id))
    ).scalar_one_or_none()
    if row:
        raise IngestionCancelledError("Ingestion was cancelled by user request.")


async def run_ingestion_pipeline(
    db: AsyncSession,
    *,
    run_id: UUID,
    settings: Settings,
    redis_client: Redis | None = None,
    llm_provider: LLMProvider | None = None,
    embedding_provider: EmbeddingProvider | None = None,
) -> IngestionRun:
    """Execute the 8-stage ingestion pipeline for run_id."""
    run = (await db.execute(select(IngestionRun).where(IngestionRun.id == run_id))).scalar_one()
    project = (await db.execute(select(Project).where(Project.id == run.project_id))).scalar_one()
    bind_contextvars(project_id=str(project.id), ingestion_run_id=str(run.id))

    stages = await ensure_stages_initialized(db, run)
    now = datetime.now(UTC)
    run.status = "running"
    run.started_at = run.started_at or now
    run.heartbeat_at = now
    project.status = "ingesting"
    await db.commit()

    if llm_provider is not None and embedding_provider is not None:
        llm = llm_provider
        embedder = embedding_provider
    else:
        resolved_llm, resolved_embedder, _ = await resolve_providers_for_scope(
            db,
            settings=settings,
            organization_id=project.organization_id,
            project_id=project.id,
            redis_client=redis_client,
        )
        llm = llm_provider or resolved_llm
        embedder = embedding_provider or resolved_embedder

    run.llm_provider = llm.provider_name
    run.llm_model = active_model_for_provider(llm, "strong")
    run.embedding_provider = embedder.provider_name
    run.embedding_model = embedder.model_name
    await db.commit()

    def _make_rate_limit_cb(stage_name: str) -> RateLimitWaitCallback:
        async def _on_wait(_wait_seconds: float, reason: str) -> None:
            stages[stage_name].detail_message = reason[:500]
            run.heartbeat_at = datetime.now(UTC)
            await db.commit()
            await _publish_progress(
                redis_client,
                run.id,
                {
                    "type": "rate_limit_wait",
                    "stage": stage_name,
                    "detail_message": stages[stage_name].detail_message,
                },
            )

        return _on_wait

    cred = (
        await db.execute(select(RepoCredential).where(RepoCredential.project_id == project.id))
    ).scalar_one_or_none()
    repo_token: str | None = None
    if cred is not None:
        repo_token = TokenEncryptor.from_settings(settings).decrypt(cred.encrypted_token)

    async def execute_stage(stage_name: str, fn: Any) -> Any:
        stage = stages[stage_name]
        if stage.status == "completed":
            return None
        await _check_not_cancelled(db, run.id)

        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            stage.status = "running"
            stage.attempt_count = attempt
            stage.started_at = datetime.now(UTC)
            stage.error_message = None
            run.heartbeat_at = datetime.now(UTC)
            await db.commit()
            await _publish_progress(
                redis_client,
                run.id,
                {"type": "stage_started", "stage": stage_name, "attempt": attempt},
            )
            t0 = time.monotonic()
            try:
                out = await fn()
                stage.status = "completed"
                stage.duration_ms = int((time.monotonic() - t0) * 1000)
                stage.completed_at = datetime.now(UTC)
                await db.commit()
                await _publish_progress(
                    redis_client,
                    run.id,
                    {
                        "type": "stage_completed",
                        "stage": stage_name,
                        "duration_ms": stage.duration_ms,
                    },
                )
                return out
            except IngestionCancelledError:
                raise
            except AppError as exc:
                # Non-retryable validation/SSRF/cap failures fail immediately with clear message
                stage.status = "failed"
                stage.error_message = exc.detail
                stage.completed_at = datetime.now(UTC)
                await db.commit()
                raise
            except Exception as exc:
                logger.warning(
                    "ingestion_stage_error",
                    stage=stage_name,
                    attempt=attempt,
                    error=str(exc),
                )
                if attempt >= max_attempts:
                    stage.status = "failed"
                    stage.error_message = (
                        f"Stage {stage_name} failed after {attempt} attempts: {exc}"
                    )
                    stage.completed_at = datetime.now(UTC)
                    await db.commit()
                    raise
                backoff = (0.5 * (2 ** (attempt - 1))) + random.uniform(0.05, 0.25)  # noqa: S311
                await asyncio.sleep(backoff)

    # Carry cross-stage workspace artifacts cleanly inside context
    parsed_pairs: list[tuple[UUID, ParsedFileResult]] = []
    filter_summary: FilterSummary | None = None
    cached_embeddings: dict[str, Any] = {}

    try:

        async def _stage_validate() -> None:
            validate_repo_url(project.repo_url, settings, resolve_dns=True)
            stages["validate_repo"].detail_message = "URL and host validated (SSRF-safe)."

        await execute_stage("validate_repo", _stage_validate)

        need_clone_phase = any(
            stages[name].status != "completed"
            for name in ("shallow_clone", "filter_files", "parse_ast")
        )

        # Run clone, filter, and parse inside a temporary directory that always cleans up on exit
        if need_clone_phase:
            with clone_repository_safely(
                repo_url=project.repo_url,
                branch=run.branch,
                token=repo_token,
                settings=settings,
            ) as workspace:

                async def _stage_clone() -> None:
                    run.commit_sha = workspace.commit_sha
                    stages[
                        "shallow_clone"
                    ].detail_message = f"Cloned commit {workspace.commit_sha[:12]}"

                await execute_stage("shallow_clone", _stage_clone)

                if workspace.is_empty:
                    raise AppError(
                        status_code=400,
                        title="Empty Repository",
                        detail="The selected branch contains no files to analyze.",
                    )

                async def _stage_filter() -> None:
                    nonlocal filter_summary
                    filter_summary = filter_repository_files(workspace.root_dir, settings)
                    stages["filter_files"].detail_message = (
                        f"Accepted {len(filter_summary.files)} files, "
                        f"skipped {filter_summary.skipped_count}."
                    )

                await execute_stage("filter_files", _stage_filter)

                async def _stage_parse() -> None:
                    assert filter_summary is not None
                    # Cache previous file summaries by content_hash before replacing
                    existing_files = (
                        (
                            await db.execute(
                                select(SourceFile).where(SourceFile.project_id == project.id)
                            )
                        )
                        .scalars()
                        .all()
                    )
                    cached_summaries = {
                        f.content_hash: f.summary for f in existing_files if f.summary
                    }
                    existing_chunks = (
                        (await db.execute(select(Chunk).where(Chunk.project_id == project.id)))
                        .scalars()
                        .all()
                    )
                    for ec in existing_chunks:
                        if ec.embedding is not None:
                            cached_embeddings[ec.content_hash] = ec.embedding

                    await db.execute(delete(Chunk).where(Chunk.project_id == project.id))
                    await db.execute(delete(Symbol).where(Symbol.project_id == project.id))
                    await db.execute(delete(SourceFile).where(SourceFile.project_id == project.id))
                    await db.flush()

                    for f in filter_summary.files:
                        lang = detect_language(f.relative_path)
                        parsed = parse_and_extract_file(
                            file_path=f.relative_path,
                            language=lang,
                            module_name=f.module_name,
                            content=f.content,
                        )
                        src_row = SourceFile(
                            project_id=project.id,
                            ingestion_run_id=run.id,
                            path=f.relative_path,
                            language=parsed.language,
                            framework=parsed.framework,
                            module_name=parsed.module_name,
                            content_hash=f.content_hash,
                            line_count=f.line_count,
                            size_bytes=f.size_bytes,
                            content=f.content,
                            summary=cached_summaries.get(f.content_hash),
                            is_fallback_parsed=parsed.is_fallback_parsed,
                        )
                        db.add(src_row)
                        await db.flush()

                        sym_rows_by_qname: dict[str, Symbol] = {}
                        for sym in parsed.symbols:
                            sym_row = Symbol(
                                project_id=project.id,
                                source_file_id=src_row.id,
                                name=sym.name,
                                qualified_name=sym.qualified_name,
                                kind=sym.kind,
                                signature=sym.signature,
                                docstring=sym.docstring,
                                line_start=sym.line_start,
                                line_end=sym.line_end,
                                metadata_json={
                                    "calls": list(sym.calls),
                                    "decorators": list(sym.decorators),
                                },
                            )
                            db.add(sym_row)
                            sym_rows_by_qname[sym.qualified_name] = sym_row
                        await db.flush()

                        for ch in parsed.chunks:
                            import hashlib

                            ch_hash = hashlib.sha256(ch.content.encode("utf-8")).hexdigest()
                            sym_id = (
                                sym_rows_by_qname[ch.symbol_name].id
                                if ch.symbol_name and ch.symbol_name in sym_rows_by_qname
                                else None
                            )
                            db.add(
                                Chunk(
                                    project_id=project.id,
                                    source_file_id=src_row.id,
                                    symbol_id=sym_id,
                                    chunk_index=ch.chunk_index,
                                    symbol_name=ch.symbol_name,
                                    file_path=f.relative_path,
                                    content=ch.content,
                                    content_hash=ch_hash,
                                    line_start=ch.line_start,
                                    line_end=ch.line_end,
                                )
                            )
                        parsed_pairs.append((src_row.id, parsed))

                    await db.flush()
                    stages["parse_ast"].detail_message = f"Parsed {len(parsed_pairs)} source files."

                await execute_stage("parse_ast", _stage_parse)

        # When resuming past parse_ast, reconstruct parsed_pairs from persisted SourceFile rows
        if not parsed_pairs and (
            stages["build_graph"].status != "completed"
            or stages["llm_enrichment"].status != "completed"
        ):
            persisted_files = (
                (await db.execute(select(SourceFile).where(SourceFile.project_id == project.id)))
                .scalars()
                .all()
            )
            for sf in persisted_files:
                parsed_pairs.append(
                    (
                        sf.id,
                        parse_and_extract_file(
                            file_path=sf.path,
                            language=sf.language,
                            module_name=sf.module_name,
                            content=sf.content,
                        ),
                    )
                )

        async def _stage_graph() -> None:
            graph_result = await build_project_graph(
                db, project_id=project.id, parsed_files=parsed_pairs
            )
            if graph_result.skipped > 0:
                stages["build_graph"].detail_message = (
                    f"Constructed {graph_result.inserted} dependency edges "
                    f"(skipped {graph_result.skipped} edges due to missing source files)."
                )
            else:
                stages["build_graph"].detail_message = (
                    f"Constructed {graph_result.inserted} dependency edges."
                )

        await execute_stage("build_graph", _stage_graph)

        async def _stage_enrichment() -> None:
            await check_llm_budgets(
                db,
                settings=settings,
                organization_id=project.organization_id,
                project_id=project.id,
            )
            # Snapshot previous file-extracted items keyed by (path, content_hash) for cache hits
            src_files = (
                (await db.execute(select(SourceFile).where(SourceFile.project_id == project.id)))
                .scalars()
                .all()
            )
            src_by_path = {sf.path: sf for sf in src_files}
            cached_items_by_file: dict[str, list[tuple[KnowledgeItem, KnowledgeEvidence]]] = (
                defaultdict(list)
            )
            prev_items = (
                (
                    await db.execute(
                        select(KnowledgeItem).where(KnowledgeItem.project_id == project.id)
                    )
                )
                .scalars()
                .all()
            )
            prev_evs = (
                (
                    await db.execute(
                        select(KnowledgeEvidence).where(KnowledgeEvidence.project_id == project.id)
                    )
                )
                .scalars()
                .all()
            )
            ev_by_prev_item = {ev.knowledge_item_id: ev for ev in prev_evs}
            for pit in prev_items:
                pev = ev_by_prev_item.get(pit.id)
                if pev is None:
                    continue
                if pit.item_type in {
                    "BusinessRule",
                    "Validation",
                    "ErrorScenario",
                    "Permission",
                    "Integration",
                }:
                    cached_items_by_file[pev.file_path].append((pit, pev))

            await db.execute(
                delete(KnowledgeEvidence).where(KnowledgeEvidence.project_id == project.id)
            )
            await db.execute(delete(KnowledgeItem).where(KnowledgeItem.project_id == project.id))
            await db.flush()

            parsed_by_path = {p.file_path: p for _, p in parsed_pairs}

            # Recompute canonical business domain per file without creating layer/doc modules
            modules_files_map: dict[str, list[SourceFile]] = defaultdict(list)
            modules_items_map: dict[str, list[KnowledgeItem]] = defaultdict(list)
            for sf in src_files:
                if is_doc_or_config_file(sf.path):
                    sf.module_name = "Documentation & Config"
                    continue
                parsed = parsed_by_path.get(sf.path)
                domain_mod = canonicalize_domain_module(
                    sf.path,
                    entities=[e.name for e in parsed.entities] if parsed else None,
                    route_paths=[r.path for r in parsed.routes] if parsed else None,
                )
                if domain_mod:
                    sf.module_name = domain_mod
                    modules_files_map[domain_mod].append(sf)
                else:
                    sf.module_name = "Shared Application"

            # Structural knowledge items directly from AST extractors (entities, routes, guards)
            for path, parsed in parsed_by_path.items():
                sf = src_by_path[path]
                file_lines = sf.content.splitlines()
                base_mod = (
                    sf.module_name
                    if sf.module_name not in {"Shared Application", "Documentation & Config"}
                    else None
                )

                for ent in parsed.entities:
                    ent_mod = (
                        base_mod
                        or canonicalize_domain_module(path, entities=[ent.name])
                        or "Shared Application"
                    )
                    ki = KnowledgeItem(
                        project_id=project.id,
                        item_type="Entity",
                        title=ent.name,
                        module_name=ent_mod,
                        summary=(
                            f"Business entity '{ent.name}' tracking fields: "
                            f"{', '.join(ent.fields[:10]) or 'none listed'}."
                        ),
                        confidence="high" if not parsed.is_fallback_parsed else "low",
                        is_fallback=parsed.is_fallback_parsed,
                        metadata_json={
                            "fields": list(ent.fields),
                            "relationships": list(ent.relationships),
                        },
                    )
                    db.add(ki)
                    await db.flush()
                    if ent_mod not in {"Shared Application", "Documentation & Config"}:
                        modules_files_map.setdefault(ent_mod, [])
                        if sf not in modules_files_map[ent_mod]:
                            modules_files_map[ent_mod].append(sf)
                        modules_items_map[ent_mod].append(ki)
                    snippet_line = (
                        file_lines[ent.line_start - 1].strip()[:300]
                        if 1 <= ent.line_start <= len(file_lines)
                        else f"class {ent.name}"
                    )
                    db.add(
                        KnowledgeEvidence(
                            project_id=project.id,
                            knowledge_item_id=ki.id,
                            source_file_id=sf.id,
                            file_path=path,
                            symbol_name=ent.name,
                            line_start=ent.line_start,
                            line_end=ent.line_end,
                            snippet=snippet_line,
                        )
                    )
                for guard in parsed.permission_guards:
                    guard_mod = (
                        base_mod
                        or canonicalize_domain_module(path, route_paths=[guard.target_symbol])
                        or "Access Control"
                    )
                    ki = KnowledgeItem(
                        project_id=project.id,
                        item_type="Role",
                        title=format_role_guard_title(
                            guard.roles_or_permissions, guard.target_symbol
                        ),
                        module_name=guard_mod,
                        summary=(
                            f"Restricts access to {guard.target_symbol.replace('_', ' ')} "
                            "by authorized user role."
                        ),
                        confidence="high",
                        is_fallback=parsed.is_fallback_parsed,
                        metadata_json={
                            "guard_name": guard.guard_name,
                            "roles": list(guard.roles_or_permissions),
                            "target_symbol": guard.target_symbol,
                        },
                    )
                    db.add(ki)
                    await db.flush()
                    modules_files_map.setdefault(guard_mod, [])
                    if sf not in modules_files_map[guard_mod]:
                        modules_files_map[guard_mod].append(sf)
                    modules_items_map[guard_mod].append(ki)
                    snippet_line = (
                        file_lines[guard.line_start - 1].strip()[:300]
                        if 1 <= guard.line_start <= len(file_lines)
                        else guard.guard_name
                    )
                    db.add(
                        KnowledgeEvidence(
                            project_id=project.id,
                            knowledge_item_id=ki.id,
                            source_file_id=sf.id,
                            file_path=path,
                            symbol_name=guard.target_symbol,
                            line_start=guard.line_start,
                            line_end=guard.line_end,
                            snippet=snippet_line,
                        )
                    )
                for route in parsed.routes:
                    route_mod = (
                        base_mod
                        or canonicalize_domain_module(path, route_paths=[route.path])
                        or "Shared Application"
                    )
                    wf_title, wf_summary = humanize_route_to_business_action(
                        route.method, route.path, route.handler_name
                    )
                    ki = KnowledgeItem(
                        project_id=project.id,
                        item_type="Workflow",
                        title=wf_title,
                        module_name=route_mod,
                        summary=wf_summary,
                        confidence="high" if not parsed.is_fallback_parsed else "low",
                        is_fallback=parsed.is_fallback_parsed,
                        metadata_json={
                            "http_method": route.method,
                            "route_path": route.path,
                            "handler_name": route.handler_name,
                        },
                    )
                    db.add(ki)
                    await db.flush()
                    if route_mod not in {"Shared Application", "Documentation & Config"}:
                        modules_files_map.setdefault(route_mod, [])
                        if sf not in modules_files_map[route_mod]:
                            modules_files_map[route_mod].append(sf)
                        modules_items_map[route_mod].append(ki)
                    snippet_line = (
                        file_lines[route.line_start - 1].strip()[:300]
                        if 1 <= route.line_start <= len(file_lines)
                        else f"{route.method} {route.path}"
                    )
                    db.add(
                        KnowledgeEvidence(
                            project_id=project.id,
                            knowledge_item_id=ki.id,
                            source_file_id=sf.id,
                            file_path=path,
                            symbol_name=route.handler_name,
                            line_start=route.line_start,
                            line_end=route.line_end,
                            snippet=snippet_line,
                        )
                    )

            # File-level LLM enrichment (content-hash cache respected when sf.summary cached)
            total_files = len(src_files)
            for file_idx, sf in enumerate(src_files, start=1):
                await _check_not_cancelled(db, run.id)
                stages["llm_enrichment"].detail_message = (
                    f"Enriching file {file_idx}/{total_files}: {sf.path}"
                )
                run.heartbeat_at = datetime.now(UTC)
                if db.bind and db.bind.dialect.name == "postgresql":
                    await db.commit()
                else:
                    await db.flush()
                if sf.summary is not None and sf.path in cached_items_by_file:
                    for old_ki, old_ev in cached_items_by_file.get(sf.path, []):
                        item_mod = (
                            canonicalize_domain_module(sf.path, entities=[old_ki.title])
                            or canonicalize_domain_module(old_ki.module_name)
                            or sf.module_name
                        )
                        restored = KnowledgeItem(
                            project_id=project.id,
                            item_type=old_ki.item_type,
                            title=old_ki.title,
                            module_name=item_mod,
                            summary=old_ki.summary,
                            confidence=old_ki.confidence,
                            is_fallback=old_ki.is_fallback,
                            metadata_json=old_ki.metadata_json,
                        )
                        db.add(restored)
                        await db.flush()
                        if item_mod not in {"Shared Application", "Documentation & Config"}:
                            modules_items_map[item_mod].append(restored)
                        db.add(
                            KnowledgeEvidence(
                                project_id=project.id,
                                knowledge_item_id=restored.id,
                                source_file_id=sf.id,
                                file_path=sf.path,
                                symbol_name=old_ev.symbol_name,
                                line_start=old_ev.line_start,
                                line_end=old_ev.line_end,
                                snippet=old_ev.snippet,
                            )
                        )
                    await record_llm_usage(
                        db,
                        organization_id=project.organization_id,
                        project_id=project.id,
                        user_id=run.trigger_user_id,
                        operation="file_enrichment",
                        prompt_version=PROMPT_VERSION,
                        result=LLMResult(
                            text="cache_hit",
                            provider=llm.provider_name,
                            model="content-hash-cache",
                            input_tokens=0,
                            output_tokens=0,
                            estimated_cost_usd=0.0,
                            cache_hit=True,
                        ),
                    )
                    continue

                header_prompt = (
                    f"Analyze file '{sf.path}' (module: {sf.module_name}, "
                    f"language: {sf.language})."
                )
                code_block = wrap_untrusted_code(sf.path, sf.content)
                user_prompt = budget_prompt_segments(
                    system_prompt=FILE_ENRICHMENT_SYSTEM,
                    header_prompt=header_prompt,
                    segments=[code_block],
                    model_id=active_model_for_provider(llm, "fast"),
                    max_output_tokens=2000,
                    capability_overrides=getattr(llm, "capability_overrides", None),
                )
                try:
                    enriched, res = await complete_structured_with_repair(
                        llm,
                        system_prompt=FILE_ENRICHMENT_SYSTEM,
                        user_prompt=user_prompt,
                        schema=FileEnrichmentSchema,
                        tier="fast",
                        on_rate_limit_wait=_make_rate_limit_cb("llm_enrichment"),
                    )
                    await record_llm_usage(
                        db,
                        organization_id=project.organization_id,
                        project_id=project.id,
                        user_id=run.trigger_user_id,
                        operation="file_enrichment",
                        prompt_version=PROMPT_VERSION,
                        result=res,
                    )
                    sf.summary = enriched.file_summary
                    for item in enriched.items:
                        if not validate_knowledge_item_evidence(item, sf):
                            continue
                        item_mod = sf.module_name
                        if item_mod in {"Shared Application", "Documentation & Config"}:
                            item_mod = (
                                canonicalize_domain_module(sf.path, entities=[item.title])
                                or sf.module_name
                            )
                        ki = KnowledgeItem(
                            project_id=project.id,
                            item_type=item.item_type,
                            title=item.title[:250],
                            module_name=item_mod,
                            summary=item.summary,
                            confidence="low" if sf.is_fallback_parsed else item.confidence.lower(),
                            is_fallback=sf.is_fallback_parsed,
                        )
                        db.add(ki)
                        await db.flush()
                        if item_mod not in {"Shared Application", "Documentation & Config"}:
                            modules_files_map.setdefault(item_mod, [])
                            if sf not in modules_files_map[item_mod]:
                                modules_files_map[item_mod].append(sf)
                            modules_items_map[item_mod].append(ki)
                        db.add(
                            KnowledgeEvidence(
                                project_id=project.id,
                                knowledge_item_id=ki.id,
                                source_file_id=sf.id,
                                file_path=sf.path,
                                symbol_name=None,
                                line_start=item.line_start,
                                line_end=item.line_end,
                                snippet=item.snippet[:400],
                            )
                        )
                except Exception as exc:
                    logger.warning("file_enrichment_item_failed", file_path=sf.path, error=str(exc))

            # Build canonical business-domain Module records (no layer/doc/config modules)
            for mod_name in sorted(modules_files_map):
                mod_files = [
                    f for f in modules_files_map[mod_name] if not is_doc_or_config_file(f.path)
                ]
                if not mod_files:
                    continue
                mod_items = modules_items_map.get(mod_name, [])
                mod_summary = synthesize_module_user_description(mod_name, mod_items)
                first_file = mod_files[0]
                ki = KnowledgeItem(
                    project_id=project.id,
                    item_type="Module",
                    title=mod_name,
                    module_name=mod_name,
                    summary=mod_summary[:500],
                    confidence="high" if mod_summary else "low",
                    is_fallback=all(f.is_fallback_parsed for f in mod_files),
                    metadata_json={
                        "file_count": len(mod_files),
                        "files": [f.path for f in mod_files[:20]],
                    },
                )
                db.add(ki)
                await db.flush()
                db.add(
                    KnowledgeEvidence(
                        project_id=project.id,
                        knowledge_item_id=ki.id,
                        source_file_id=first_file.id,
                        file_path=first_file.path,
                        symbol_name=None,
                        line_start=1,
                        line_end=min(20, first_file.line_count),
                        snippet=first_file.content.splitlines()[0][:200]
                        if first_file.content
                        else mod_name,
                    )
                )

            total_items = len(
                (
                    await db.execute(
                        select(KnowledgeItem.id).where(KnowledgeItem.project_id == project.id)
                    )
                )
                .scalars()
                .all()
            )
            stages["llm_enrichment"].detail_message = f"Extracted {total_items} knowledge items."

        await execute_stage("llm_enrichment", _stage_enrichment)

        async def _stage_plain_summary() -> None:
            await check_llm_budgets(
                db,
                settings=settings,
                organization_id=project.organization_id,
                project_id=project.id,
            )
            src_files = (
                (await db.execute(select(SourceFile).where(SourceFile.project_id == project.id)))
                .scalars()
                .all()
            )
            src_by_path = {sf.path: sf for sf in src_files}
            all_items = (
                (
                    await db.execute(
                        select(KnowledgeItem).where(KnowledgeItem.project_id == project.id)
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
            ev_by_item: dict[Any, list[KnowledgeEvidence]] = {}
            for ev in evidences:
                ev_by_item.setdefault(ev.knowledge_item_id, []).append(ev)

            plain_summary, summary_results = await generate_plain_language_summary(
                llm=llm,
                project_name=project.name,
                commit_sha=run.commit_sha or "",
                items=list(all_items),
                ev_by_item=ev_by_item,
                src_by_path=src_by_path,
                on_rate_limit_wait=_make_rate_limit_cb("plain_language_summary"),
            )
            for sres in summary_results:
                await record_llm_usage(
                    db,
                    organization_id=project.organization_id,
                    project_id=project.id,
                    user_id=run.trigger_user_id,
                    operation="plain_language_summary",
                    prompt_version=PROMPT_VERSION,
                    result=sres,
                )

            langs = sorted({f.language for f in src_files})
            frameworks = sorted({f.framework for f in src_files if f.framework})
            purpose_text = " ".join(stmt.text for stmt in plain_summary.overview[:2]) or (
                f"Plain-language summary of verified behavior for {project.name}."
            )
            project.brief_json = {
                "purpose": purpose_text,
                "major_capabilities": [c.text for c in plain_summary.capabilities],
                "key_workflows": [s.text for s in plain_summary.main_process],
                "plain_summary": plain_summary.model_dump(),
                "technical_snapshot": {
                    "languages": langs,
                    "frameworks": frameworks,
                    "file_count": len(src_files),
                    "commit_sha": run.commit_sha,
                    "has_fallback_files": any(f.is_fallback_parsed for f in src_files),
                },
            }
            stages["plain_language_summary"].detail_message = (
                f"Verified {len(plain_summary.overview)} overview sentences and "
                f"{len(plain_summary.roles)} role profiles."
            )

        await execute_stage("plain_language_summary", _stage_plain_summary)

        async def _stage_embed() -> None:
            chunks = (
                (
                    await db.execute(
                        select(Chunk)
                        .where(Chunk.project_id == project.id)
                        .order_by(Chunk.file_path.asc(), Chunk.chunk_index.asc())
                    )
                )
                .scalars()
                .all()
            )

            target_dims = int(getattr(embedder, "dimensions", 384))
            embedding_changed = (
                project.embedding_model != embedder.model_name
                or project.embedding_dimensions != target_dims
            )
            uncached_chunks: list[Chunk] = []
            for chunk_row in chunks:
                cached_vec = cached_embeddings.get(chunk_row.content_hash)
                if (
                    not embedding_changed
                    and cached_vec is not None
                    and isinstance(cached_vec, list)
                    and len(cached_vec) == target_dims
                ):
                    chunk_row.embedding = cached_vec
                else:
                    uncached_chunks.append(chunk_row)

            batch_size = 32
            for start in range(0, len(uncached_chunks), batch_size):
                await _check_not_cancelled(db, run.id)
                batch = uncached_chunks[start : start + batch_size]
                texts = [f"{c.file_path} {c.symbol_name or ''}\n{c.content}" for c in batch]
                vectors = await embedder.embed_texts(texts)
                for chunk_row, vec in zip(batch, vectors, strict=True):
                    chunk_row.embedding = vec
                    target_dims = len(vec) if vec else target_dims
            project.embedding_provider = embedder.provider_name
            project.embedding_model = embedder.model_name
            project.embedding_dimensions = target_dims
            await db.flush()

            if db.bind and db.bind.dialect.name == "postgresql":
                await db.execute(
                    text(
                        "UPDATE chunks SET search_tsv = to_tsvector('english', "
                        "coalesce(file_path, '') || ' ' || coalesce(symbol_name, '') "
                        "|| ' ' || content) WHERE project_id = :pid"
                    ),
                    {"pid": project.id},
                )
            stages[
                "embed_and_index"
            ].detail_message = (
                f"Indexed {len(chunks)} AST chunks ({embedder.model_name}, {target_dims}d)."
            )

        await execute_stage("embed_and_index", _stage_embed)

        async def _stage_ready() -> None:
            mod_count = int(
                (
                    await db.execute(
                        select(KnowledgeItem.id).where(
                            KnowledgeItem.project_id == project.id,
                            KnowledgeItem.item_type == "Module",
                        )
                    )
                )
                .scalars()
                .all()
                .__len__()
            )
            rule_count = int(
                (
                    await db.execute(
                        select(KnowledgeItem.id).where(
                            KnowledgeItem.project_id == project.id,
                            KnowledgeItem.item_type.in_(
                                ["BusinessRule", "Validation", "Permission"]
                            ),
                        )
                    )
                )
                .scalars()
                .all()
                .__len__()
            )
            project.analyzed_commit_sha = run.commit_sha
            project.analyzed_at = datetime.now(UTC)
            project.status = "ready"
            project.module_count = mod_count
            project.rule_count = rule_count
            run.status = "completed"
            run.completed_at = datetime.now(UTC)
            run.stats_json = {"modules": mod_count, "rules": rule_count}
            stages["mark_ready"].detail_message = "Project is ready for Q&A and analysis."

        await execute_stage("mark_ready", _stage_ready)
        await _publish_progress(
            redis_client,
            run.id,
            {"type": "run_completed", "status": "completed", "commit_sha": run.commit_sha},
        )
        return run

    except IngestionCancelledError as exc:
        run.status = "cancelled"
        run.error_message = str(exc)
        run.completed_at = datetime.now(UTC)
        project.status = "ready" if project.analyzed_commit_sha else "cancelled"
        await db.commit()
        await _publish_progress(
            redis_client, run.id, {"type": "run_cancelled", "status": "cancelled"}
        )
        return run
    except Exception as exc:
        err_detail = exc.detail if isinstance(exc, AppError) else str(exc)
        run.status = "failed"
        run.error_message = err_detail
        run.completed_at = datetime.now(UTC)
        project.status = "failed"
        await db.commit()
        await _publish_progress(
            redis_client, run.id, {"type": "run_failed", "status": "failed", "error": err_detail}
        )
        return run
