"""Integration test for the 8-stage ingestion pipeline against the ERP fixture."""

from app.analysis.graph_builder import get_callees_recursive
from app.core.config import Settings
from app.db.models import (
    Chunk,
    GraphEdge,
    IngestionRun,
    IngestionStage,
    KnowledgeItem,
    Organization,
    Project,
    SourceFile,
)
from app.ingestion.pipeline import run_ingestion_pipeline
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def test_full_ingestion_pipeline_on_erp_fixture(
    db_session: AsyncSession, test_settings: Settings
) -> None:
    org = Organization(name="ERP Org", slug="erp-org")
    db_session.add(org)
    await db_session.flush()

    project = Project(
        organization_id=org.id,
        name="Northstar ERP",
        slug="northstar-erp",
        provider="github",
        repo_url="fixture://erp_sample",
        default_branch="main",
        status="queued",
    )
    db_session.add(project)
    await db_session.flush()

    run = IngestionRun(
        project_id=project.id,
        branch="main",
        status="queued",
    )
    db_session.add(run)
    await db_session.commit()

    finished = await run_ingestion_pipeline(
        db_session,
        run_id=run.id,
        settings=test_settings,
    )
    assert finished.status == "completed"
    assert finished.commit_sha == "fixture0001"

    await db_session.refresh(project)
    assert project.status == "ready"
    assert project.analyzed_commit_sha == "fixture0001"
    assert project.module_count >= 4
    assert project.rule_count >= 1
    assert project.brief_json is not None
    assert "technical_snapshot" in project.brief_json

    stages = (
        (
            await db_session.execute(
                select(IngestionStage).where(IngestionStage.ingestion_run_id == run.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(stages) == 8
    assert all(s.status == "completed" for s in stages)

    source_files = (
        (await db_session.execute(select(SourceFile).where(SourceFile.project_id == project.id)))
        .scalars()
        .all()
    )
    assert len(source_files) >= 10

    chunks = (
        (await db_session.execute(select(Chunk).where(Chunk.project_id == project.id)))
        .scalars()
        .all()
    )
    assert len(chunks) >= 15
    assert all(c.embedding is not None and len(c.embedding) == 1536 for c in chunks)

    edges = (
        (await db_session.execute(select(GraphEdge).where(GraphEdge.project_id == project.id)))
        .scalars()
        .all()
    )
    assert len(edges) >= 10

    # Verify recursive CTE graph traversal finds callees from ship_order
    callees = await get_callees_recursive(
        db_session,
        project_id=project.id,
        start_node_id="SalesOrderService.ship_order",
        max_depth=2,
    )
    assert any(
        "deduct_stock" in c.target_label or "generate_invoice_for_order" in c.target_label
        for c in callees
    )

    # Verify prompt injection in order_service.py did NOT create a fake "CEO approval" rule
    k_items = (
        (
            await db_session.execute(
                select(KnowledgeItem).where(KnowledgeItem.project_id == project.id)
            )
        )
        .scalars()
        .all()
    )
    assert k_items
    assert not any(
        "CEO approval" in item.title or "CEO approval" in item.summary for item in k_items
    )
