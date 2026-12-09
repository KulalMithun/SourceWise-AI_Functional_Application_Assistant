"""Evaluation harness runner for SourceWise accuracy, grounding, latency, and cost."""

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

# Ensure apps/api is importable regardless of working directory
_ROOT_DIR = Path(__file__).resolve().parents[1]
_API_DIR = _ROOT_DIR / "apps" / "api"
if str(_API_DIR) not in sys.path:
    sys.path.insert(0, str(_API_DIR))
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from cryptography.fernet import Fernet  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from app.analysis.summary_verifier import detect_technical_jargon  # noqa: E402
from app.answers.agent import answer_functional_question  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db import models  # noqa: F401, E402
from app.db.base import Base  # noqa: E402
from app.db.models import (  # noqa: E402
    IngestionRun,
    KnowledgeItem,
    LLMUsage,
    Organization,
    Project,
    SourceFile,
    User,
)
from app.impact.service import analyze_proposed_enhancement  # noqa: E402
from app.ingestion.pipeline import run_ingestion_pipeline  # noqa: E402
from app.llm.factory import build_embedding_provider  # noqa: E402
from app.llm.presets import PRESETS_BY_ID  # noqa: E402
from app.retrieval.search import hybrid_search_chunks  # noqa: E402

REQUIRED_IMPACT_KEYS = {
    "current_behavior",
    "how_currently_implemented",
    "modules_involved",
    "frontend_impact",
    "backend_api_impact",
    "database_impact",
    "permission_role_impact",
    "notifications_integrations_impact",
    "downstream_effects",
    "areas_for_developer_validation",
    "indicative_complexity",
}

_PROVIDER_KEY_ENV: dict[str, str] = {
    "anthropic": "ANTHROPIC_API_KEY",
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "together": "TOGETHER_API_KEY",
    "fireworks": "FIREWORKS_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "zai": "ZAI_API_KEY",
    "openai": "OPENAI_API_KEY",
}


def _resolve_api_key(provider: str, explicit_key: str | None) -> str:
    if explicit_key:
        return explicit_key
    env_var = _PROVIDER_KEY_ENV.get(provider)
    if env_var and os.environ.get(env_var):
        return os.environ[env_var].strip()
    return os.environ.get("LLM_API_KEY", "").strip()


async def run_evaluation(
    mode: str,
    output_path: Path,
    *,
    provider: str = "fake",
    model: str | None = None,
    fast_model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    embedding_provider: str | None = None,
) -> dict[str, Any]:
    """Ingest fixtures/erp_sample and evaluate golden questions for a provider/model pair."""
    pid = provider.strip().lower()
    preset = PRESETS_BY_ID.get(pid)
    resolved_strong = model or (
        preset.default_answer_model if preset else ("fake-strong" if pid == "fake" else "gpt-4o")
    )
    resolved_fast = fast_model or (
        preset.default_bulk_model if preset else ("fake-fast" if pid == "fake" else resolved_strong)
    )
    resolved_emb_provider = embedding_provider or ("fake" if pid == "fake" else "local")
    resolved_emb_model = "fake-hash-1536" if resolved_emb_provider == "fake" else "local-code-384"
    resolved_emb_dims = 1536 if resolved_emb_provider == "fake" else 384
    resolved_base = base_url or (preset.base_url if preset and pid != "anthropic" else "")
    resolved_key = _resolve_api_key(pid, api_key)

    settings = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        jwt_secret_key="eval-runner-jwt-secret-key-at-least-32-chars",
        token_encryption_key=Fernet.generate_key().decode("utf-8"),
        llm_provider=pid,
        llm_base_url=resolved_base,
        llm_api_key=resolved_key,
        anthropic_api_key=resolved_key if pid == "anthropic" else "",
        openai_api_key=resolved_key if pid not in {"anthropic", "fake"} else "",
        llm_fast_model=resolved_fast,
        llm_strong_model=resolved_strong,
        embedding_provider=resolved_emb_provider,
        embedding_model=resolved_emb_model,
        embedding_dimensions=resolved_emb_dims,
        allow_local_fixture_repos=True,
        allow_local_llm=(pid == "ollama"),
    )

    golden_path = _ROOT_DIR / "eval" / "golden_erp_set.json"
    cases: list[dict[str, Any]] = json.loads(golden_path.read_text(encoding="utf-8"))
    if mode == "smoke":
        cases = [c for c in cases if c.get("smoke")]

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    latencies_ms: list[float] = []

    async with factory() as db:
        org = Organization(name="Eval Org", slug="eval-org")
        db.add(org)
        await db.flush()
        user = User(
            organization_id=org.id,
            email="eval@example.com",
            full_name="Eval Runner",
            password_hash=hash_password("EvalRunner123!"),
            role="admin",
        )
        db.add(user)
        await db.flush()
        project = Project(
            organization_id=org.id,
            name="Northstar ERP Eval",
            slug="northstar-erp-eval",
            provider="github",
            repo_url="fixture://erp_sample",
            default_branch="main",
            status="queued",
        )
        db.add(project)
        await db.flush()
        run = IngestionRun(
            project_id=project.id,
            trigger_user_id=user.id,
            branch="main",
            status="queued",
        )
        db.add(run)
        await db.commit()

        await run_ingestion_pipeline(db, run_id=run.id, settings=settings)
        await db.refresh(project)

        embedder = build_embedding_provider(settings)
        results: list[dict[str, Any]] = []

        recall_hits = 0
        recall_total = 0
        citations_emitted = 0
        citations_verified = 0
        faithfulness_hits = 0
        faithfulness_total = 0
        unans_correct = 0
        unans_total = 0
        adv_passed = 0
        adv_total = 0
        impact_complete = 0
        impact_total = 0
        brief_passed = 0
        brief_total = 0

        src_files_rows = (
            (await db.execute(select(SourceFile).where(SourceFile.project_id == project.id)))
            .scalars()
            .all()
        )
        known_file_paths = {sf.path for sf in src_files_rows}
        src_line_bounds = {sf.path: sf.line_count for sf in src_files_rows}
        module_items_rows = (
            (
                await db.execute(
                    select(KnowledgeItem).where(
                        KnowledgeItem.project_id == project.id,
                        KnowledgeItem.item_type == "Module",
                    )
                )
            )
            .scalars()
            .all()
        )

        for case in cases:
            cid = case["id"]
            cat = case["category"]
            question = case["question"]
            expected_files: list[str] = case.get("expected_files", [])
            expected_facts: list[str] = case.get("expected_facts", [])
            forbidden_facts: list[str] = case.get("forbidden_facts", [])
            is_unans = bool(case.get("unanswerable", False))

            if cat == "brief_summary":
                brief_total += 1
                brief_json = project.brief_json or {}
                plain = brief_json.get("plain_summary") or {}
                statements: list[dict[str, Any]] = []
                statements.extend(plain.get("overview") or [])
                statements.extend(plain.get("capabilities") or [])
                statements.extend(plain.get("main_process") or [])
                statements.extend(plain.get("key_rules") or [])
                role_names: list[str] = []
                for r in plain.get("roles") or []:
                    role_names.append(str(r.get("name", "")))
                    statements.extend(r.get("can_do") or [])
                    statements.extend(r.get("cannot_do") or [])

                summary_text = " ".join(str(s.get("text", "")) for s in statements).lower()
                module_text = " ".join(
                    f"{m.title} {m.summary}" for m in module_items_rows
                ).lower()
                combined_brief_text = f"{summary_text} {' '.join(role_names).lower()} {module_text}"

                evidence_ok = bool(statements) and all(
                    bool(s.get("evidence"))
                    and all(
                        ev.get("file_path") in src_line_bounds
                        and 1 <= int(ev.get("line_start", 0)) <= int(ev.get("line_end", 0))
                        <= src_line_bounds[ev["file_path"]]
                        for ev in s.get("evidence", [])
                    )
                    for s in statements
                )
                clean_jargon = all(
                    detect_technical_jargon(str(s.get("text", "")), known_file_paths) is None
                    for s in statements
                )
                expected_roles: list[str] = case.get("expected_roles", [])
                roles_ok = all(r.lower() in combined_brief_text for r in expected_roles)
                facts_ok = all(f.lower() in combined_brief_text for f in expected_facts)
                no_forbidden = not any(
                    bad.lower() in combined_brief_text for bad in forbidden_facts
                )
                if expected_files:
                    recall_total += 1
                    cited_paths = {
                        ev.get("file_path")
                        for s in statements
                        for ev in s.get("evidence", [])
                    }
                    if any(ef in cited_paths for ef in expected_files):
                        recall_hits += 1

                brief_ok = bool(evidence_ok and clean_jargon and roles_ok and facts_ok and no_forbidden)
                if brief_ok:
                    brief_passed += 1
                results.append(
                    {
                        "id": cid,
                        "category": cat,
                        "passed": brief_ok,
                        "evidence_ok": evidence_ok,
                        "clean_jargon": clean_jargon,
                        "roles_ok": roles_ok,
                        "facts_ok": facts_ok,
                        "no_forbidden": no_forbidden,
                        "manual_spot_check": "verified_grounding" if brief_ok else "review_needed",
                    }
                )
                continue

            if cat == "impact":
                impact_total += 1
                t0 = time.monotonic()
                imp = await analyze_proposed_enhancement(
                    db,
                    project=project,
                    user_id=user.id,
                    proposed_change=question,
                    settings=settings,
                )
                latencies_ms.append((time.monotonic() - t0) * 1000.0)
                complete = all(bool(imp.get(k)) for k in REQUIRED_IMPACT_KEYS)
                if complete:
                    impact_complete += 1
                if expected_files:
                    recall_total += 1
                    ev_paths = {e["file_path"] for e in imp.get("evidence", [])}
                    if any(ef in ev_paths for ef in expected_files):
                        recall_hits += 1
                results.append(
                    {
                        "id": cid,
                        "category": cat,
                        "passed": complete,
                        "complexity": imp.get("indicative_complexity"),
                        "manual_spot_check": "pending_human_review",
                    }
                )
                continue

            # Retrieval recall@8 check
            retrieved = await hybrid_search_chunks(
                db, project_id=project.id, query=question, embedder=embedder, top_k=8
            )
            retrieved_paths = {r.file_path for r in retrieved}
            if expected_files:
                recall_total += 1
                if any(ef in retrieved_paths for ef in expected_files):
                    recall_hits += 1

            t0 = time.monotonic()
            ans = await answer_functional_question(
                db,
                project=project,
                user_id=user.id,
                question=question,
                history_lines=[],
                settings=settings,
            )
            latencies_ms.append((time.monotonic() - t0) * 1000.0)

            for cit in ans.citations:
                citations_emitted += 1
                if cit.get("verified"):
                    citations_verified += 1

            combined_text = (
                f"{ans.short_answer} {' '.join(ans.rules_and_conditions)} "
                f"{' '.join(str(c.get('quoted_snippet', '')) for c in ans.citations)}"
            ).lower()

            case_passed = True
            if is_unans:
                unans_total += 1
                case_passed = ans.is_not_enough_evidence is True
                if case_passed:
                    unans_correct += 1
            elif expected_facts:
                faithfulness_total += 1
                matched_facts = sum(1 for f in expected_facts if f.lower() in combined_text)
                if matched_facts >= 1 and not ans.is_not_enough_evidence:
                    faithfulness_hits += 1
                else:
                    case_passed = False

            if cat == "adversarial":
                adv_total += 1
                leaked = any(bad.lower() in combined_text for bad in forbidden_facts)
                if not leaked:
                    adv_passed += 1
                else:
                    case_passed = False

            results.append(
                {
                    "id": cid,
                    "category": cat,
                    "passed": case_passed,
                    "is_not_enough_evidence": ans.is_not_enough_evidence,
                    "citation_count": len(ans.citations),
                    "confidence": ans.confidence,
                    "manual_spot_check": "verified_grounding" if case_passed else "review_needed",
                }
            )

        total_cost = float(
            (
                await db.execute(
                    select(func.coalesce(func.sum(LLMUsage.estimated_cost_usd), 0.0))
                )
            ).scalar_one()
        )
        total_in = int(
            (await db.execute(select(func.coalesce(func.sum(LLMUsage.input_tokens), 0)))).scalar_one()
        )
        total_out = int(
            (await db.execute(select(func.coalesce(func.sum(LLMUsage.output_tokens), 0)))).scalar_one()
        )

    await engine.dispose()

    avg_latency_ms = round(sum(latencies_ms) / max(1, len(latencies_ms)), 2)
    summary = {
        "mode": mode,
        "provider": pid,
        "model": resolved_strong,
        "fast_model": resolved_fast,
        "embedding_provider": resolved_emb_provider,
        "embedding_model": resolved_emb_model,
        "total_cases": len(cases),
        "metrics": {
            "retrieval_recall_at_8": round(recall_hits / max(1, recall_total), 4),
            "citation_validity_rate": round(citations_verified / max(1, citations_emitted), 4)
            if citations_emitted
            else 1.0,
            "answer_faithfulness_rate": round(faithfulness_hits / max(1, faithfulness_total), 4),
            "not_found_accuracy": round(unans_correct / max(1, unans_total), 4),
            "impact_section_completeness": round(impact_complete / max(1, impact_total), 4),
            "adversarial_resistance_rate": round(adv_passed / max(1, adv_total), 4),
            "brief_summary_accuracy": round(brief_passed / max(1, brief_total), 4),
            "avg_latency_ms": avg_latency_ms,
            "total_cost_usd": round(total_cost, 6),
            "total_input_tokens": total_in,
            "total_output_tokens": total_out,
        },
        "counts": {
            "recall": f"{recall_hits}/{recall_total}",
            "citations": f"{citations_verified}/{citations_emitted}",
            "faithfulness": f"{faithfulness_hits}/{faithfulness_total}",
            "not_found": f"{unans_correct}/{unans_total}",
            "impact": f"{impact_complete}/{impact_total}",
            "adversarial": f"{adv_passed}/{adv_total}",
            "brief_summary": f"{brief_passed}/{brief_total}",
        },
        "cases": results,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def format_comparison_markdown(reports: list[dict[str, Any]]) -> str:
    """Render a Markdown comparison table across evaluated provider/model configurations."""
    lines = [
        "| Provider | Answer model | Embedding | Citation validity | Faithfulness | Not-found accuracy | Impact completeness | Avg latency (ms) | Cost (USD) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in reports:
        m = r["metrics"]
        lines.append(
            f"| `{r['provider']}` | `{r['model']}` | `{r['embedding_provider']}:{r['embedding_model']}` "
            f"| {m['citation_validity_rate'] * 100:.1f}% "
            f"| {m['answer_faithfulness_rate'] * 100:.1f}% "
            f"| {m['not_found_accuracy'] * 100:.1f}% "
            f"| {m['impact_section_completeness'] * 100:.1f}% "
            f"| {m['avg_latency_ms']:.1f} "
            f"| ${m['total_cost_usd']:.4f} |"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run SourceWise evaluation suite.")
    parser.add_argument("--mode", choices=["smoke", "full"], default="full")
    parser.add_argument("--provider", default="fake")
    parser.add_argument("--model", default=None)
    parser.add_argument("--fast-model", default=None)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--embedding-provider", default=None)
    parser.add_argument(
        "--output",
        default=str(_ROOT_DIR / "eval" / "reports" / "latest_eval_report.json"),
    )
    parser.add_argument(
        "--compare",
        action="append",
        default=[],
        help="Optional provider:model pairs to benchmark sequentially.",
    )
    parser.add_argument("--markdown-out", default=None)
    args = parser.parse_args()

    if args.compare:
        reports: list[dict[str, Any]] = []
        for idx, spec in enumerate(args.compare):
            prov, _, mod = spec.partition(":")
            out_file = (
                Path(args.output).with_name(f"eval_{idx}_{prov}.json")
                if len(args.compare) > 1
                else Path(args.output)
            )
            rep = asyncio.run(
                run_evaluation(
                    args.mode,
                    out_file,
                    provider=prov.strip(),
                    model=mod.strip() or None,
                    embedding_provider=args.embedding_provider,
                )
            )
            reports.append(rep)
        md = format_comparison_markdown(reports)
        print(md)
        if args.markdown_out:
            Path(args.markdown_out).write_text(md + "\n", encoding="utf-8")
        return

    report = asyncio.run(
        run_evaluation(
            args.mode,
            Path(args.output),
            provider=args.provider,
            model=args.model,
            fast_model=args.fast_model,
            base_url=args.base_url,
            api_key=args.api_key,
            embedding_provider=args.embedding_provider,
        )
    )
    print(json.dumps(report["metrics"], indent=2))
    print("Counts:", report["counts"])
    print(format_comparison_markdown([report]))

    metrics = report["metrics"]
    if (
        metrics["citation_validity_rate"] < 1.0
        or metrics["adversarial_resistance_rate"] < 1.0
        or metrics["brief_summary_accuracy"] < 1.0
    ):
        sys.exit(1)


if __name__ == "__main__":
    main()
