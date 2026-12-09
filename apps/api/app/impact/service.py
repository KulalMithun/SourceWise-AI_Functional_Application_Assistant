"""Enhancement impact analysis service combining graph signals and LLM explanation."""

from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.graph_builder import get_callers_recursive
from app.answers.verifier import CandidateCitation, verify_citations
from app.core.config import Settings
from app.db.models import Project, SourceFile
from app.impact.scorer import ComplexitySignals, compute_indicative_complexity
from app.llm.base import (
    EmbeddingProvider,
    LLMProvider,
    active_model_for_provider,
    budget_prompt_segments,
    check_llm_budgets,
    complete_structured_with_repair,
    record_llm_usage,
)
from app.llm.factory import resolve_providers_for_scope
from app.prompts.v1 import IMPACT_ANALYSIS_SYSTEM, PROMPT_VERSION, wrap_untrusted_code
from app.retrieval.search import ReadOnlyProjectToolbox


class ImpactDraftSchema(BaseModel):
    current_behavior: str
    how_currently_implemented: str
    modules_involved: list[str] = Field(default_factory=list)
    frontend_impact: str
    backend_api_impact: str
    database_impact: str
    permission_role_impact: str
    notifications_integrations_impact: str
    downstream_effects: str
    areas_for_developer_validation: list[str] = Field(default_factory=list)
    complexity_explanation: str


def _sanitize_mermaid_label(text: str) -> str:
    """Strip Mermaid-breaking delimiter characters and bound label length."""
    cleaned = (
        text.replace('"', "'")
        .replace("[", "(")
        .replace("]", ")")
        .replace("`", "")
        .replace("\n", " ")
        .strip()
    )
    return cleaned[:48] or "Application"


def _build_impact_mermaid(
    modules: list[str],
    layers: list[str],
    dependent_count: int,
    complexity_label: str,
) -> str:
    """Build a deterministic Mermaid impact flowchart from graph and layer signals."""
    lines = [
        "flowchart LR",
        f'    CHG["Proposed Change ({complexity_label})"]',
    ]
    mod_list = modules[:5] or ["Core Application"]
    for idx, mod in enumerate(mod_list):
        lines.append(f'    M{idx}["Module: {_sanitize_mermaid_label(mod)}"]')
        lines.append(f"    CHG --> M{idx}")

    layer_list = layers[:5] or ["Service"]
    for l_idx, layer in enumerate(layer_list):
        lines.append(f'    L{l_idx}["Layer: {_sanitize_mermaid_label(layer)}"]')
        for m_idx in range(len(mod_list)):
            lines.append(f"    M{m_idx} --> L{l_idx}")

    lines.append(f'    DOWN["Downstream Callers ({dependent_count} files)"]')
    for l_idx in range(len(layer_list)):
        lines.append(f"    L{l_idx} --> DOWN")

    return "\n".join(lines)


def _infer_layers(file_paths: list[str], source_by_path: dict[str, SourceFile]) -> list[str]:
    layers: set[str] = set()
    for p in file_paths:
        low = p.lower()
        sf = source_by_path.get(p)
        if low.endswith((".tsx", ".jsx")) or "frontend" in low or "ui" in low:
            layers.add("UI")
        if "route" in low or "controller" in low or "api" in low:
            layers.add("API")
        if "service" in low or "workflow" in low or "orchestrator" in low:
            layers.add("Service")
        if "model" in low or "entity" in low or "schema" in low or "migration" in low:
            layers.add("Data")
        if "notif" in low or "webhook" in low or "integration" in low:
            layers.add("Integration")
        if sf and sf.framework == "react-nextjs":
            layers.add("UI")
    return sorted(layers) or ["Service"]


async def analyze_proposed_enhancement(
    db: AsyncSession,
    *,
    project: Project,
    user_id: UUID,
    proposed_change: str,
    settings: Settings,
    llm_provider: LLMProvider | None = None,
    embedding_provider: EmbeddingProvider | None = None,
) -> dict[str, Any]:
    """Analyze proposed enhancement with deterministic graph complexity scoring and evidence."""
    await check_llm_budgets(
        db, settings=settings, organization_id=project.organization_id, project_id=project.id
    )

    if llm_provider is not None and embedding_provider is not None:
        llm = llm_provider
        embedder = embedding_provider
    else:
        resolved_llm, resolved_embedder, _ = await resolve_providers_for_scope(
            db, settings=settings, organization_id=project.organization_id, project_id=project.id
        )
        llm = llm_provider or resolved_llm
        embedder = embedding_provider or resolved_embedder
    toolbox = ReadOnlyProjectToolbox(db, project.id, embedder)

    chunks = await toolbox.search_code(proposed_change, top_k=8)
    touched_files = sorted({c.file_path for c in chunks})

    all_files = (
        (await db.execute(select(SourceFile).where(SourceFile.project_id == project.id)))
        .scalars()
        .all()
    )
    by_path = {f.path: f for f in all_files}

    layers = _infer_layers(touched_files, by_path)
    schema_changes = any(
        k in proposed_change.lower()
        for k in (
            "multiple",
            "level",
            "partial",
            "status",
            "column",
            "table",
            "field",
            "approval",
            "schema",
        )
    ) or ("Data" in layers)

    dependent_nodes: set[str] = set()
    for ch in chunks[:4]:
        if ch.symbol_name:
            callers = await get_callers_recursive(
                db, project_id=project.id, target_node_id=ch.symbol_name, max_depth=2
            )
            for caller in callers:
                dependent_nodes.add(caller.source_node_id)

    has_tests = any("test" in f.path.lower() or "spec" in f.path.lower() for f in all_files)

    signals = ComplexitySignals(
        files_touched=max(1, len(touched_files)),
        layers_crossed=layers,
        schema_changes=schema_changes,
        dependent_count=len(dependent_nodes),
        has_tests_for_area=has_tests,
    )
    complexity = compute_indicative_complexity(signals)

    evidence_blocks = [
        wrap_untrusted_code(c.file_path, c.content, start_line=c.line_start) for c in chunks
    ]
    header_prompt = (
        f"Project: {project.name} (commit: {project.analyzed_commit_sha})\n"
        f"Proposed Enhancement: {proposed_change}\n"
        f"Computed Deterministic Complexity: {complexity.label} ({complexity.score}/100)\n"
        f"Signals: files_touched={signals.files_touched}, layers={signals.layers_crossed}, "
        f"schema_changes={signals.schema_changes}, dependents={signals.dependent_count}, "
        f"has_tests={signals.has_tests_for_area}"
    )
    user_prompt = budget_prompt_segments(
        system_prompt=IMPACT_ANALYSIS_SYSTEM,
        header_prompt=header_prompt,
        segments=evidence_blocks,
        model_id=active_model_for_provider(llm, "strong"),
        max_output_tokens=2400,
        capability_overrides=getattr(llm, "capability_overrides", None),
    )

    draft, res = await complete_structured_with_repair(
        llm,
        system_prompt=IMPACT_ANALYSIS_SYSTEM,
        user_prompt=user_prompt,
        schema=ImpactDraftSchema,
        tier="strong",
        max_tokens=2400,
    )
    await record_llm_usage(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user_id,
        operation="impact_analysis",
        prompt_version=PROMPT_VERSION,
        result=res,
    )

    # Verify top chunk citations cleanly
    cand_citations = [
        CandidateCitation(
            file_path=c.file_path,
            symbol_name=c.symbol_name,
            line_start=c.line_start,
            line_end=c.line_end,
            quoted_snippet=c.content.splitlines()[0] if c.content else c.file_path,
        )
        for c in chunks[:5]
        if c.content.strip()
    ]
    ver_report = await verify_citations(
        db,
        project=project,
        candidates=cand_citations,
        claimed_confidence="high",
        allow_empty_without_rejection=True,
    )

    await db.commit()

    modules_involved = draft.modules_involved or sorted(
        {by_path[p].module_name for p in touched_files if p in by_path}
    )

    return {
        "proposed_change": proposed_change,
        "analyzed_commit_sha": project.analyzed_commit_sha,
        "llm_provider": res.provider,
        "llm_model": res.model,
        "current_behavior": draft.current_behavior,
        "how_currently_implemented": draft.how_currently_implemented,
        "modules_involved": modules_involved,
        "frontend_impact": draft.frontend_impact,
        "backend_api_impact": draft.backend_api_impact,
        "database_impact": draft.database_impact,
        "permission_role_impact": draft.permission_role_impact,
        "notifications_integrations_impact": draft.notifications_integrations_impact,
        "downstream_effects": draft.downstream_effects,
        "areas_for_developer_validation": draft.areas_for_developer_validation,
        "indicative_complexity": complexity.label,
        "complexity_score": complexity.score,
        "complexity_explanation": draft.complexity_explanation,
        "mermaid_diagram": _build_impact_mermaid(
            modules_involved,
            signals.layers_crossed,
            signals.dependent_count,
            complexity.label,
        ),
        "complexity_signals": {
            "files_touched": signals.files_touched,
            "layers_crossed": signals.layers_crossed,
            "schema_changes": signals.schema_changes,
            "dependent_count": signals.dependent_count,
            "has_tests_for_area": signals.has_tests_for_area,
            "breakdown": complexity.breakdown,
        },
        "evidence": [
            {
                "file_path": vc.file_path,
                "symbol_name": vc.symbol_name,
                "line_start": vc.line_start,
                "line_end": vc.line_end,
                "quoted_snippet": vc.quoted_snippet,
                "verified": vc.verified,
                "permalink_url": vc.permalink_url,
            }
            for vc in ver_report.citations
            if vc.verified
        ],
    }
