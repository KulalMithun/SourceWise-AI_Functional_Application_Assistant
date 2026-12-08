"""Integration tests for the 8-stage ingestion pipeline, graph inspection, resume, and cancel."""

from collections.abc import AsyncGenerator

from app.analysis.graph_builder import get_callees_recursive, get_callers_recursive
from app.core.config import Settings
from app.core.csrf import CSRF_HEADER_NAME
from app.core.security import hash_password
from app.db import models  # noqa: F401
from app.db.base import Base
from app.db.models import (
    Chunk,
    GraphEdge,
    IngestionRun,
    IngestionStage,
    KnowledgeItem,
    Organization,
    Project,
    ProjectMember,
    SourceFile,
    User,
)
from app.db.session import get_db_session
from app.ingestion.pipeline import ensure_stages_initialized, run_ingestion_pipeline
from app.main import create_app
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


async def test_full_ingestion_pipeline_and_graph_inspection(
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

    run = IngestionRun(project_id=project.id, branch="main", status="queued")
    db_session.add(run)
    await db_session.commit()

    finished = await run_ingestion_pipeline(db_session, run_id=run.id, settings=test_settings)
    assert finished.status == "completed"
    assert finished.commit_sha is not None
    assert len(finished.commit_sha) == 40
    assert finished.commit_sha != "fixture0001"

    await db_session.refresh(project)
    assert project.status == "ready"
    assert project.analyzed_commit_sha == finished.commit_sha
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
    assert len(stages) == 9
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

    # Graph inspection across edge types & recursive CTEs
    edges = (
        (await db_session.execute(select(GraphEdge).where(GraphEdge.project_id == project.id)))
        .scalars()
        .all()
    )
    edge_types = {e.edge_type for e in edges}
    assert "route_to_handler" in edge_types
    assert "permission_guard_applies_to" in edge_types
    assert "ui_component_to_api_call" in edge_types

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

    callers = await get_callers_recursive(
        db_session,
        project_id=project.id,
        target_node_id="deduct_stock",
        max_depth=2,
    )
    assert any("ship_order" in c.source_node_id for c in callers)

    # Prompt injection in order_service.py must not create fake CEO approval knowledge items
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


async def test_ingestion_resume_and_cancel_and_idempotency(test_settings: Settings) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as session:
            yield session

    app = create_app(test_settings)
    app.dependency_overrides[get_db_session] = override_get_db

    async with factory() as db:
        org = Organization(name="Resume Org", slug="resume-org")
        db.add(org)
        await db.flush()
        pm = User(
            organization_id=org.id,
            email="pm@example.com",
            full_name="Priya PM",
            password_hash=hash_password("MemberAPass0rd!"),
            role="member",
        )
        db.add(pm)
        await db.flush()
        project = Project(
            organization_id=org.id,
            name="Resume ERP",
            slug="resume-erp",
            provider="github",
            repo_url="fixture://erp_sample",
            default_branch="main",
            status="pending",
        )
        db.add(project)
        await db.flush()
        db.add(ProjectMember(project_id=project.id, user_id=pm.id, granted_by_user_id=pm.id))
        await db.commit()
        project_id = project.id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "pm@example.com", "password": "MemberAPass0rd!"},
        )
        assert login.status_code == 200
        csrf = login.json()["csrf_token"]

        # 1. Idempotency-Key on resync avoids duplicate runs
        r1 = await client.post(
            f"/api/v1/projects/{project_id}/resync",
            headers={CSRF_HEADER_NAME: csrf, "Idempotency-Key": "sync-key-1"},
        )
        r2 = await client.post(
            f"/api/v1/projects/{project_id}/resync",
            headers={CSRF_HEADER_NAME: csrf, "Idempotency-Key": "sync-key-1"},
        )
        assert r1.status_code == 202
        assert r2.status_code == 202
        assert r1.json()["id"] == r2.json()["id"]
        run_id_str = r1.json()["id"]

        # 2. Cancel queued run via API
        cancel_resp = await client.post(
            f"/api/v1/projects/{project_id}/ingestions/{run_id_str}/cancel",
            headers={CSRF_HEADER_NAME: csrf},
        )
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == "cancelled"

        # 3. Retry cancelled run -> completes end-to-end
        retry_resp = await client.post(
            f"/api/v1/projects/{project_id}/ingestions/{run_id_str}/retry",
            headers={CSRF_HEADER_NAME: csrf},
        )
        assert retry_resp.status_code == 202
        assert retry_resp.json()["status"] == "queued"

    # 4. Run stages 1-4 then mark stage 5 failed and resume from stage 5 without re-cloning
    async with factory() as db:
        from uuid import UUID

        run_uuid = UUID(run_id_str)
        finished = await run_ingestion_pipeline(db, run_id=run_uuid, settings=test_settings)
        assert finished.status == "completed"

        # Simulate partial failure at stage 5 on a new run after parse_ast succeeded
        run2 = IngestionRun(
            project_id=project_id,
            branch="main",
            commit_sha="fixture0001",
            status="failed",
        )
        db.add(run2)
        await db.flush()
        stages = await ensure_stages_initialized(db, run2)
        for name in ("validate_repo", "shallow_clone", "filter_files", "parse_ast"):
            stages[name].status = "completed"
        stages["build_graph"].status = "failed"
        await db.commit()

        resumed = await run_ingestion_pipeline(db, run_id=run2.id, settings=test_settings)
        assert resumed.status == "completed"
        edges_after = (
            (await db.execute(select(GraphEdge).where(GraphEdge.project_id == project_id)))
            .scalars()
            .all()
        )
        assert len(edges_after) >= 10

    # 5. Mid-pipeline cancellation flag stops execution cleanly
    async with factory() as db:
        run3 = IngestionRun(
            project_id=project_id,
            branch="main",
            status="queued",
            cancel_requested=True,
        )
        db.add(run3)
        await db.commit()
        halted = await run_ingestion_pipeline(db, run_id=run3.id, settings=test_settings)
        assert halted.status == "cancelled"

    await engine.dispose()
