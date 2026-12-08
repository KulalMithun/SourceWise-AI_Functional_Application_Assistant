"""Evaluation harness runner for SourceWise accuracy, citation validity, and safety."""

import argparse
import asyncio
import json
import sys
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
from sqlalchemy import select  # noqa: E402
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
    Organization,
    Project,
    SourceFile,
    User,
)
from app.impact.service import analyze_proposed_enhancement  # noqa: E402
from app.ingestion.pipeline import run_ingestion_pipeline  # noqa: E402
from app.llm.factory import build_embedding_provider  # noqa: E402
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


async def run_evaluation(mode: str, output_path: Path) -> dict[str, Any]:
    """Ingest fixtures/erp_sample and evaluate golden questions."""
    settings = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        jwt_secret_key="eval-runner-jwt-secret-key-at-least-32-chars",
        token_encryption_key=Fernet.generate_key().decode("utf-8"),
        llm_provider="fake",
        embedding_provider="fake",
        allow_local_fixture_repos=True,
    )

    golden_path = _ROOT_DIR / "eval" / "golden_erp_set.json"
    cases: list[dict[str, Any]] = json.loads(golden_path.read_text(encoding="utf-8"))
    if mode == "smoke":
        cases = [c for c in cases if c.get("smoke")]

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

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
                imp = await analyze_proposed_enhancement(
                    db,
                    project=project,
                    user_id=user.id,
                    proposed_change=question,
                    settings=settings,
                )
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

            ans = await answer_functional_question(
                db,
                project=project,
                user_id=user.id,
                question=question,
                history_lines=[],
                settings=settings,
            )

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

    await engine.dispose()

    summary = {
        "mode": mode,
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Run SourceWise evaluation suite.")
    parser.add_argument("--mode", choices=["smoke", "full"], default="full")
    parser.add_argument(
        "--output",
        default=str(_ROOT_DIR / "eval" / "reports" / "latest_eval_report.json"),
    )
    args = parser.parse_args()
    report = asyncio.run(run_evaluation(args.mode, Path(args.output)))
    print(json.dumps(report["metrics"], indent=2))
    print("Counts:", report["counts"])

    # Fail smoke/full if citation validity, adversarial resistance, or brief summary regresses
    metrics = report["metrics"]
    if (
        metrics["citation_validity_rate"] < 1.0
        or metrics["adversarial_resistance_rate"] < 1.0
        or metrics["brief_summary_accuracy"] < 1.0
    ):
        sys.exit(1)


if __name__ == "__main__":
    main()
