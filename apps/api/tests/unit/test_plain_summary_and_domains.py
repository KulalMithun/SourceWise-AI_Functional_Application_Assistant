"""Tests for plain-language summary grounding, domain naming, and jargon filtering."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from app.analysis.summary_verifier import (
    CitedStatement,
    PlainLanguageRole,
    PlainLanguageSummarySchema,
    SummaryEvidenceRef,
    detect_technical_jargon,
    generate_plain_language_summary,
    humanize_route_to_business_action,
    synthesize_module_user_description,
)
from app.core.config import Settings
from app.db.models import (
    IngestionRun,
    KnowledgeEvidence,
    KnowledgeItem,
    Organization,
    Project,
    SourceFile,
)
from app.ingestion.file_filter import (
    canonicalize_domain_module,
    infer_module_name,
    is_doc_or_config_file,
)
from app.ingestion.pipeline import run_ingestion_pipeline
from app.llm.base import LLMResult, ModelTier
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def _src_file(project_id: uuid.UUID, path: str, lines: int = 80) -> SourceFile:
    return SourceFile(
        project_id=project_id,
        path=path,
        language="python",
        module_name="Sales Orders",
        content_hash="a" * 64,
        line_count=lines,
        size_bytes=512,
        content="pass\n" * lines,
    )


def _knowledge_item(
    project_id: uuid.UUID,
    module_name: str,
    item_type: str,
    title: str,
    summary: str,
) -> KnowledgeItem:
    return KnowledgeItem(
        id=uuid.uuid4(),
        project_id=project_id,
        module_name=module_name,
        item_type=item_type,
        title=title,
        summary=summary,
        confidence="high",
    )


def test_domain_module_naming_skips_layers_and_docs_and_merges_duplicates() -> None:
    assert is_doc_or_config_file("README.md") is True
    assert is_doc_or_config_file("pyproject.toml") is True
    assert is_doc_or_config_file("backend/sales/order_service.py") is False

    assert infer_module_name("README.md", []) == "Documentation & Config"
    assert infer_module_name("backend/api/routes.py", []) == "Shared Application"
    assert infer_module_name("backend/sales/order_service.py", []) == "Sales Orders"
    assert infer_module_name("backend/core/utils/helpers.py", []) not in {
        "api",
        "backend",
        "core",
        "utils",
        "common",
    }
    assert canonicalize_domain_module("api") is None
    assert canonicalize_domain_module("backend") is None
    assert canonicalize_domain_module("orders") == canonicalize_domain_module("sales")
    assert canonicalize_domain_module("warehouse") == canonicalize_domain_module("inventory")
    assert canonicalize_domain_module("billing") == canonicalize_domain_module("invoices")


def test_workflow_humanizer_and_module_user_descriptions() -> None:
    title, desc = humanize_route_to_business_action(
        "POST",
        "/api/v1/warehouses/{warehouseId}/dispatch",
        handler_name="dispatchWarehouse",
    )
    assert title == "Dispatch stock from a warehouse"
    assert "POST" not in title
    assert "/api/" not in title
    assert ".ts" not in desc

    pid = uuid.uuid4()
    empty_desc = synthesize_module_user_description("Unknown Module", [])
    assert empty_desc == ""

    mod_item = _knowledge_item(
        pid,
        "Sales Orders",
        "Workflow",
        "Submit a sales order",
        "Submits a draft customer order after checking credit limits.",
    )
    sales_desc = synthesize_module_user_description("Sales Orders", [mod_item])
    assert sales_desc
    assert "implements functional business logic" not in sales_desc.lower()


def test_detect_technical_jargon_catches_paths_endpoints_and_code() -> None:
    known = {"backend/sales/order_service.py"}
    assert (
        detect_technical_jargon("Check backend/sales/order_service.py for limits", known)
        is not None
    )
    assert detect_technical_jargon("Call POST /sales-orders/{id}/submit", known) is not None
    assert detect_technical_jargon("OrderService handles submit_order checks", known) is not None
    assert (
        detect_technical_jargon(
            "Sales staff must request manager approval for orders above five thousand dollars.",
            known,
        )
        is None
    )


class _RetryThenCleanLLM:
    """Emits technical jargon and invalid evidence on attempt 1, then clean summary on attempt 2."""

    provider_name = "mock"

    def __init__(self, valid_path: str) -> None:
        self.calls = 0
        self.prompts: list[str] = []
        self.valid_path = valid_path

    async def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
    ) -> LLMResult:
        del system_prompt, tier, temperature, max_tokens
        self.calls += 1
        self.prompts.append(user_prompt)
        ev = SummaryEvidenceRef(file_path=self.valid_path, line_start=1, line_end=15)
        bad_ev = SummaryEvidenceRef(file_path="missing/ghost.py", line_start=1, line_end=5)

        if self.calls == 1:
            draft = PlainLanguageSummarySchema(
                overview=[
                    CitedStatement(
                        text="Check routes.py via POST /sales-orders/{id}/submit first.",
                        evidence=[ev],
                    ),
                    CitedStatement(text="Managers review large orders.", evidence=[bad_ev]),
                    CitedStatement(text="Approved orders reserve warehouse stock.", evidence=[ev]),
                ],
                roles=[],
                capabilities=[],
                main_process=[
                    CitedStatement(text="Staff create a customer order.", evidence=[ev]),
                    CitedStatement(text="System checks credit limits.", evidence=[ev]),
                    CitedStatement(text="Managers approve big orders.", evidence=[ev]),
                    CitedStatement(text="Warehouse staff pack the items.", evidence=[ev]),
                    CitedStatement(text="Finance team sends the bill.", evidence=[ev]),
                ],
                key_rules=[],
                unconfirmed=[],
            )
            return LLMResult(
                text=draft.model_dump_json(),
                provider="mock",
                model="m1",
                input_tokens=10,
                output_tokens=10,
                estimated_cost_usd=0.0,
            )

        clean = PlainLanguageSummarySchema(
            overview=[
                CitedStatement(
                    text="Staff use this system to track sales orders and stock.", evidence=[ev]
                ),
                CitedStatement(
                    text="Managers approve large purchases before teams fulfill them.",
                    evidence=[ev],
                ),
                CitedStatement(
                    text="Warehouse teams pack goods and billing records each invoice.",
                    evidence=[ev],
                ),
            ],
            roles=[
                PlainLanguageRole(
                    name="Sales Representative",
                    can_do=[
                        CitedStatement(text="Create and submit customer orders.", evidence=[ev])
                    ],
                    cannot_do=[CitedStatement(text="Approve supplier purchases.", evidence=[ev])],
                )
            ],
            capabilities=[CitedStatement(text="Submit customer orders", evidence=[ev])],
            main_process=[
                CitedStatement(text="Staff create a draft customer order.", evidence=[ev]),
                CitedStatement(
                    text="The system checks credit limits and available stock.", evidence=[ev]
                ),
                CitedStatement(
                    text="Managers review orders that exceed spending limits.", evidence=[ev]
                ),
                CitedStatement(
                    text="Warehouse clerks dispatch packed goods to customers.", evidence=[ev]
                ),
                CitedStatement(
                    text="Billing records send invoices to the finance ledger.", evidence=[ev]
                ),
            ],
            key_rules=[
                CitedStatement(
                    text="Orders above five thousand dollars require manager approval first.",
                    evidence=[ev],
                )
            ],
            unconfirmed=[],
        )
        return LLMResult(
            text=clean.model_dump_json(),
            provider="mock",
            model="m1",
            input_tokens=10,
            output_tokens=10,
            estimated_cost_usd=0.0,
        )

    async def stream(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
    ) -> AsyncIterator[str]:
        del system_prompt, user_prompt, tier, temperature, max_tokens
        yield ""


class _AlwaysUnverifiedLLM:
    """Always returns an unverified statement so fallback moves it to unconfirmed."""

    provider_name = "mock"

    def __init__(self, valid_path: str) -> None:
        self.valid_path = valid_path

    async def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
    ) -> LLMResult:
        del system_prompt, user_prompt, tier, temperature, max_tokens
        ev = SummaryEvidenceRef(file_path=self.valid_path, line_start=1, line_end=10)
        ghost = SummaryEvidenceRef(file_path="no/such_file.py", line_start=999, line_end=1005)
        draft = PlainLanguageSummarySchema(
            overview=[
                CitedStatement(text="Orders follow credit checks.", evidence=[ev]),
                CitedStatement(text="Payroll tax exports run nightly.", evidence=[ghost]),
                CitedStatement(text="Billing sends approved invoices.", evidence=[ev]),
            ],
            roles=[],
            capabilities=[],
            main_process=[
                CitedStatement(text="Step one starts an order.", evidence=[ev]),
                CitedStatement(text="Step two checks available stock.", evidence=[ev]),
                CitedStatement(text="Step three confirms approval.", evidence=[ev]),
                CitedStatement(text="Step four ships the order.", evidence=[ev]),
                CitedStatement(text="Step five updates the invoice.", evidence=[ev]),
            ],
            key_rules=[],
            unconfirmed=[],
        )
        return LLMResult(
            text=draft.model_dump_json(),
            provider="mock",
            model="m2",
            input_tokens=10,
            output_tokens=10,
            estimated_cost_usd=0.0,
        )

    async def stream(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
    ) -> AsyncIterator[str]:
        del system_prompt, user_prompt, tier, temperature, max_tokens
        yield ""


async def test_plain_summary_retries_on_jargon_and_moves_unverified_to_unconfirmed() -> None:
    pid = uuid.uuid4()
    sf = _src_file(pid, "backend/sales/order_service.py", lines=50)
    it = _knowledge_item(
        pid,
        "Sales Orders",
        "BusinessRule",
        "Credit check",
        "Orders above five thousand dollars require manager approval.",
    )
    ev = KnowledgeEvidence(
        project_id=pid,
        knowledge_item_id=it.id,
        file_path=sf.path,
        line_start=1,
        line_end=15,
        snippet="check limit",
    )

    retry_llm = _RetryThenCleanLLM(sf.path)
    summary, results = await generate_plain_language_summary(
        llm=retry_llm,
        project_name="Northstar ERP",
        commit_sha="abcdef1234",
        items=[it],
        ev_by_item={it.id: [ev]},
        src_by_path={sf.path: sf},
    )
    assert retry_llm.calls == 2
    assert len(results) == 2
    assert "Previous draft failed verification checks" in retry_llm.prompts[1]
    assert len(summary.overview) == 3

    always_bad = _AlwaysUnverifiedLLM(sf.path)
    safe_summary, bad_results = await generate_plain_language_summary(
        llm=always_bad,
        project_name="Northstar ERP",
        commit_sha="abcdef1234",
        items=[it],
        ev_by_item={it.id: [ev]},
        src_by_path={sf.path: sf},
    )
    assert len(bad_results) == 3
    overview_texts = [s.text for s in safe_summary.overview]
    assert all("Payroll tax" not in t for t in overview_texts)
    assert any("Payroll tax" in note for note in safe_summary.unconfirmed)


@pytest.mark.asyncio
async def test_fixture_ingestion_plain_summary_has_evidence_and_zero_jargon(
    db_session: AsyncSession, test_settings: Settings
) -> None:
    org = Organization(name="Test Org", slug="test-org-plain")
    db_session.add(org)
    await db_session.flush()

    project = Project(
        organization_id=org.id,
        name="Northstar ERP",
        slug="northstar-plain-check",
        provider="github",
        repo_url="fixture://erp_sample",
        default_branch="main",
        status="queued",
    )
    db_session.add(project)
    await db_session.flush()
    run = IngestionRun(project_id=project.id, branch="main", status="queued")
    db_session.add(run)
    await db_session.commit()

    await run_ingestion_pipeline(db_session, run_id=run.id, settings=test_settings)
    await db_session.refresh(project)

    brief = project.brief_json or {}
    plain = brief.get("plain_summary")
    assert isinstance(plain, dict)
    assert 3 <= len(plain["overview"]) <= 5
    assert 5 <= len(plain["main_process"]) <= 6
    assert len(plain["key_rules"]) <= 5
    assert len(plain["roles"]) >= 1

    src_files = (
        (await db_session.execute(select(SourceFile).where(SourceFile.project_id == project.id)))
        .scalars()
        .all()
    )
    src_by_path = {sf.path: sf for sf in src_files}
    known_paths = set(src_by_path.keys())

    all_statements: list[dict[str, Any]] = []
    all_statements.extend(plain["overview"])
    all_statements.extend(plain["capabilities"])
    all_statements.extend(plain["main_process"])
    all_statements.extend(plain["key_rules"])
    for role in plain["roles"]:
        all_statements.extend(role["can_do"])
        all_statements.extend(role["cannot_do"])

    for stmt in all_statements:
        text = stmt["text"]
        assert detect_technical_jargon(text, known_paths) is None, f"Leaked jargon in: {text}"
        refs = stmt["evidence"]
        assert len(refs) >= 1, f"Missing evidence on: {text}"
        for ref in refs:
            sf = src_by_path.get(ref["file_path"])
            assert sf is not None
            assert 1 <= ref["line_start"] <= ref["line_end"] <= sf.line_count

    modules = (
        (
            await db_session.execute(
                select(KnowledgeItem).where(
                    KnowledgeItem.project_id == project.id,
                    KnowledgeItem.item_type == "Module",
                )
            )
        )
        .scalars()
        .all()
    )
    mod_names = {m.module_name.lower() for m in modules}
    assert mod_names.isdisjoint({"api", "backend", "core", "utils", "common"})
    assert all("implements functional business logic" not in m.summary.lower() for m in modules)

    workflows = (
        (
            await db_session.execute(
                select(KnowledgeItem).where(
                    KnowledgeItem.project_id == project.id,
                    KnowledgeItem.item_type == "Workflow",
                )
            )
        )
        .scalars()
        .all()
    )
    for wf in workflows:
        assert not wf.title.startswith(("GET ", "POST ", "PUT ", "PATCH ", "DELETE "))
