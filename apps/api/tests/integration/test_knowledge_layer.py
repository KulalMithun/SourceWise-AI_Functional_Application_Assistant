"""Integration tests for Phase 3 Knowledge Layer: evidence enforcement, caching, and Brief."""

from app.core.config import Settings
from app.db.models import (
    IngestionRun,
    KnowledgeEvidence,
    KnowledgeItem,
    LLMUsage,
    Organization,
    Project,
    SourceFile,
)
from app.ingestion.pipeline import (
    ExtractedKnowledgeDTO,
    run_ingestion_pipeline,
    validate_knowledge_item_evidence,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def test_every_knowledge_item_has_valid_evidence_and_caching_works(
    db_session: AsyncSession, test_settings: Settings
) -> None:
    org = Organization(name="Knowledge Org", slug="knowledge-org")
    db_session.add(org)
    await db_session.flush()

    project = Project(
        organization_id=org.id,
        name="Northstar ERP",
        slug="northstar-knowledge",
        provider="github",
        repo_url="fixture://erp_sample",
        default_branch="main",
        status="queued",
    )
    db_session.add(project)
    await db_session.flush()

    run1 = IngestionRun(project_id=project.id, branch="main", status="queued")
    db_session.add(run1)
    await db_session.commit()

    await run_ingestion_pipeline(db_session, run_id=run1.id, settings=test_settings)
    await db_session.refresh(project)

    # 1. Verify EVERY knowledge item has >= 1 valid KnowledgeEvidence pointing to real source lines
    items = (
        (
            await db_session.execute(
                select(KnowledgeItem).where(KnowledgeItem.project_id == project.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(items) >= 10
    item_types = {it.item_type for it in items}
    assert {"Module", "BusinessRule", "Entity", "Role", "Workflow"} <= item_types

    src_files = (
        (await db_session.execute(select(SourceFile).where(SourceFile.project_id == project.id)))
        .scalars()
        .all()
    )
    src_by_path = {sf.path: sf for sf in src_files}

    evs = (
        (
            await db_session.execute(
                select(KnowledgeEvidence).where(KnowledgeEvidence.project_id == project.id)
            )
        )
        .scalars()
        .all()
    )
    evs_by_item: dict[object, list[KnowledgeEvidence]] = {}
    for ev in evs:
        evs_by_item.setdefault(ev.knowledge_item_id, []).append(ev)

    for ki in items:
        item_evs = evs_by_item.get(ki.id, [])
        assert len(item_evs) >= 1, f"KnowledgeItem '{ki.title}' missing evidence"
        for ev in item_evs:
            assert ev.file_path in src_by_path
            sf = src_by_path[ev.file_path]
            assert 1 <= ev.line_start <= ev.line_end <= sf.line_count
            assert ev.snippet.strip()

    # 2. Verify fabricated / mismatched evidence is rejected by validate_knowledge_item_evidence
    sample_sf = src_by_path["backend/purchase/po_service.py"]
    bad_item = ExtractedKnowledgeDTO(
        item_type="BusinessRule",
        title="Fabricated Rule",
        summary="Fake rule",
        confidence="high",
        file_path="backend/purchase/po_service.py",
        line_start=1,
        line_end=2,
        snippet="THIS_SNIPPET_DOES_NOT_EXIST_IN_FILE",
    )
    assert validate_knowledge_item_evidence(bad_item, sample_sf) is False

    # 3. Verify Project Brief reads in functional business language
    assert project.brief_json is not None
    purpose = str(project.brief_json.get("purpose", ""))
    assert "business" in purpose.lower()
    assert "def " not in purpose and "class " not in purpose

    # 4. Re-run ingestion on unchanged files -> file_enrichment hits content-hash cache
    run2 = IngestionRun(project_id=project.id, branch="main", status="queued")
    db_session.add(run2)
    await db_session.commit()
    await run_ingestion_pipeline(db_session, run_id=run2.id, settings=test_settings)

    cache_hits = (
        (
            await db_session.execute(
                select(LLMUsage).where(
                    LLMUsage.project_id == project.id,
                    LLMUsage.cache_hit.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(cache_hits) >= 10
