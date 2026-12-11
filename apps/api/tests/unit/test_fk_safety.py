"""Unit tests for foreign-key safety in build_project_graph and record_llm_usage."""

import uuid

import pytest
from app.analysis.graph_builder import build_project_graph
from app.analysis.models import ExtractedEntity, ParsedFileResult
from app.db.models import GraphEdge, LLMUsage, Organization, Project, SourceFile
from app.llm.base import LLMResult, record_llm_usage
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_build_project_graph_filters_orphaned_evidence_file_ids(
    db_session: AsyncSession,
) -> None:
    await db_session.execute(text("PRAGMA foreign_keys = ON"))
    org = Organization(name="Org", slug="org-fk-graph")
    db_session.add(org)
    await db_session.flush()

    project = Project(
        organization_id=org.id,
        name="FK Graph Test",
        slug="fk-graph-test",
        provider="github",
        repo_url="fixture://erp_sample",
    )
    db_session.add(project)
    await db_session.flush()

    valid_sf = SourceFile(
        project_id=project.id,
        path="app/valid.py",
        language="python",
        module_name="Orders",
        content_hash="0" * 64,
        size_bytes=100,
        line_count=20,
        content="class Order:\n    pass\n",
    )
    db_session.add(valid_sf)
    await db_session.flush()

    missing_file_id = uuid.uuid4()
    valid_parsed = ParsedFileResult(
        file_path="app/valid.py",
        language="python",
        framework=None,
        module_name="Orders",
        is_fallback_parsed=False,
        entities=[
            ExtractedEntity(
                name="Order",
                fields=("id",),
                relationships=("Customer",),
                line_start=1,
                line_end=2,
            )
        ],
    )
    orphan_parsed = ParsedFileResult(
        file_path="app/missing.py",
        language="python",
        framework=None,
        module_name="Orders",
        is_fallback_parsed=False,
        entities=[
            ExtractedEntity(
                name="Ghost",
                fields=("id",),
                relationships=("Order",),
                line_start=1,
                line_end=2,
            )
        ],
    )

    result = await build_project_graph(
        db_session,
        project_id=project.id,
        parsed_files=[(valid_sf.id, valid_parsed), (missing_file_id, orphan_parsed)],
    )
    assert result.inserted >= 1
    assert result.skipped >= 1

    rows = (
        (await db_session.execute(select(GraphEdge).where(GraphEdge.project_id == project.id)))
        .scalars()
        .all()
    )
    assert all(r.evidence_file_id == valid_sf.id for r in rows)


@pytest.mark.asyncio
async def test_record_llm_usage_skips_missing_project_without_poisoning_tx(
    db_session: AsyncSession,
) -> None:
    await db_session.execute(text("PRAGMA foreign_keys = ON"))
    org = Organization(name="Org", slug="org-fk-usage")
    db_session.add(org)
    await db_session.flush()

    missing_project_id = uuid.uuid4()
    res = LLMResult(
        text="ok",
        provider="openrouter",
        model="meta/muse-ember-1.1:free",
        input_tokens=10,
        output_tokens=5,
        estimated_cost_usd=0.0,
    )
    # Must not raise IntegrityError or break the caller's session
    await record_llm_usage(
        db_session,
        organization_id=org.id,
        project_id=missing_project_id,
        user_id=None,
        operation="file_enrichment",
        prompt_version="v1",
        result=res,
    )
    await db_session.commit()

    count = (await db_session.execute(select(LLMUsage))).scalars().all()
    assert count == []

    # Now create a real project and verify usage IS recorded
    project = Project(
        organization_id=org.id,
        name="Valid Project",
        slug="valid-project-usage",
        provider="github",
        repo_url="fixture://erp_sample",
    )
    db_session.add(project)
    await db_session.flush()

    await record_llm_usage(
        db_session,
        organization_id=org.id,
        project_id=project.id,
        user_id=None,
        operation="plain_language_summary",
        prompt_version="v1",
        result=res,
    )
    await db_session.commit()

    rows = (
        (await db_session.execute(select(LLMUsage).where(LLMUsage.project_id == project.id)))
        .scalars()
        .all()
    )
    assert len(rows) == 1
