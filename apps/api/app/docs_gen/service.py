"""Structured document builder and async DOCX/PDF generation service."""

from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import GeneratedDocument, KnowledgeEvidence, KnowledgeItem, Project
from app.docs_gen.docx_renderer import render_docx
from app.docs_gen.model import (
    DocEvidenceItem,
    DocSection,
    DocTable,
    DocumentTemplate,
    StructuredDocument,
)
from app.docs_gen.pdf_renderer import WeasyPrintPdfRenderer
from app.llm.factory import get_effective_llm_config_info

TEMPLATE_LABELS: dict[DocumentTemplate, str] = {
    "functional_help_guide": "Functional Help Guide",
    "module_spec": "Module Specification",
    "role_permission_matrix": "Role & Permission Matrix",
    "business_rules_catalog": "Business Rules Catalog",
    "project_overview": "Project Functional Overview",
}


async def build_structured_document(
    db: AsyncSession,
    *,
    project: Project,
    template: DocumentTemplate,
    prompt: str,
) -> StructuredDocument:
    """Assemble a StructuredDocument directly from verified project knowledge and evidence."""
    items = (
        (
            await db.execute(
                select(KnowledgeItem)
                .where(KnowledgeItem.project_id == project.id)
                .order_by(KnowledgeItem.item_type.asc(), KnowledgeItem.title.asc())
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
    ev_by_item: dict[UUID, list[KnowledgeEvidence]] = {}
    for ev in evidences:
        ev_by_item.setdefault(ev.knowledge_item_id, []).append(ev)

    p_low = prompt.lower()
    module_names = sorted({it.module_name for it in items})
    focused_modules = [m for m in module_names if m.lower() in p_low]
    if focused_modules and template in {"functional_help_guide", "module_spec"}:
        filtered_items = [
            it for it in items if it.module_name in focused_modules or it.item_type == "Role"
        ]
    else:
        filtered_items = list(items)

    brief = project.brief_json or {}
    sections: list[DocSection] = []
    raw_plain = brief.get("plain_summary")
    plain_summary = raw_plain if isinstance(raw_plain, dict) else None
    overview_items = (plain_summary or {}).get("overview") or []
    overview_text = " ".join(
        str(item.get("text", "")).strip()
        for item in overview_items
        if isinstance(item, dict) and str(item.get("text", "")).strip()
    ) or str(
        brief.get(
            "purpose",
            f"Functional documentation for {project.name} from repo analysis.",
        )
    )

    sections.append(
        DocSection(
            heading="Executive Functional Summary",
            paragraphs=[
                overview_text,
                f"Request scope: {prompt}",
            ],
            bullets=[str(c) for c in brief.get("major_capabilities", [])[:8]],
        )
    )

    if template in {"functional_help_guide", "module_spec", "project_overview"}:
        mod_rows = [
            [it.module_name, it.title, it.summary[:140]]
            for it in filtered_items
            if it.item_type in {"Module", "Workflow"}
        ]
        sections.append(
            DocSection(
                heading="Modules & Functional Capabilities",
                paragraphs=[
                    "The table below summarizes the modules and operational flows verified in code."
                ],
                tables=[DocTable(headers=["Module", "Capability", "Summary"], rows=mod_rows)]
                if mod_rows
                else [],
                diagram_mermaid=(
                    "flowchart LR\n  User([Business User]) --> UI[Application UI]\n"
                    "  UI --> API[Validated APIs]\n  API --> Rules[Business Rules & Data]"
                ),
            )
        )

    if template in {"functional_help_guide", "role_permission_matrix", "project_overview"}:
        role_rows = [
            [it.module_name, it.title, it.summary[:140]]
            for it in filtered_items
            if it.item_type in {"Role", "Permission"}
        ]
        sections.append(
            DocSection(
                heading="Roles & Permissions Matrix",
                paragraphs=[
                    "Access restrictions and role guards verified from source decorators/guards."
                ],
                tables=[DocTable(headers=["Module", "Role / Guard", "Restriction"], rows=role_rows)]
                if role_rows
                else [],
            )
        )

    if template in {
        "functional_help_guide",
        "business_rules_catalog",
        "module_spec",
        "project_overview",
    }:
        rule_rows = [
            [it.module_name, it.item_type, it.title, it.summary[:140]]
            for it in filtered_items
            if it.item_type in {"BusinessRule", "Validation", "ErrorScenario"}
        ]
        sections.append(
            DocSection(
                heading="Business Rules & Validations",
                paragraphs=[
                    "Enforced business constraints and error scenarios backed by source lines."
                ],
                tables=[
                    DocTable(headers=["Module", "Category", "Rule", "Behavior"], rows=rule_rows)
                ]
                if rule_rows
                else [],
            )
        )

    if template in {"module_spec", "project_overview"}:
        ent_rows = [
            [it.title, it.module_name, it.summary[:160]]
            for it in filtered_items
            if it.item_type == "Entity"
        ]
        sections.append(
            DocSection(
                heading="Data Entities & Integrations",
                paragraphs=["Core business entities and outbound integration touchpoints."],
                tables=[DocTable(headers=["Entity", "Module", "Details"], rows=ent_rows)]
                if ent_rows
                else [],
            )
        )

    appendix: list[DocEvidenceItem] = []
    seen_ev: set[tuple[str, str]] = set()
    for it in filtered_items:
        for ev in ev_by_item.get(it.id, []):
            key = (ev.file_path, f"{ev.line_start}-{ev.line_end}")
            if key in seen_ev:
                continue
            seen_ev.add(key)
            appendix.append(
                DocEvidenceItem(
                    item_title=it.title,
                    file_path=ev.file_path,
                    line_range=f"L{ev.line_start}-L{ev.line_end}",
                    snippet=ev.snippet,
                )
            )

    title_prefix = TEMPLATE_LABELS.get(template, "Functional Documentation")
    focus_suffix = f" ({', '.join(focused_modules)})" if focused_modules else ""
    return StructuredDocument(
        title=f"{project.name} - {title_prefix}{focus_suffix}",
        subtitle=f"Prepared for Project Managers and Business Analysts: {prompt[:140]}",
        project_name=project.name,
        template=template,
        commit_sha=project.analyzed_commit_sha or "unindexed",
        sections=sections,
        evidence_appendix=appendix[:60],
    )


async def process_document_generation_job(
    db: AsyncSession, *, document_id: UUID, settings: Settings
) -> str:
    """Build StructuredDocument, export DOCX and PDF to disk, and update row."""
    doc_row = (
        await db.execute(select(GeneratedDocument).where(GeneratedDocument.id == document_id))
    ).scalar_one()
    project = (
        await db.execute(select(Project).where(Project.id == doc_row.project_id))
    ).scalar_one()

    doc_row.status = "generating"
    await db.commit()

    try:
        cfg_info = await get_effective_llm_config_info(
            db,
            settings=settings,
            organization_id=project.organization_id,
            project_id=project.id,
        )
        tpl: DocumentTemplate = doc_row.template  # type: ignore[assignment]
        structured = await build_structured_document(
            db, project=project, template=tpl, prompt=doc_row.prompt
        )
        out_dir = Path(settings.artifact_storage_dir) / str(project.id)
        docx_path = out_dir / f"{doc_row.id}.docx"
        pdf_path = out_dir / f"{doc_row.id}.pdf"

        render_docx(structured, docx_path)
        WeasyPrintPdfRenderer().render(structured, pdf_path)

        doc_row.structured_doc_json = structured.model_dump()
        doc_row.llm_provider = cfg_info.provider
        doc_row.llm_model = cfg_info.answer_model
        doc_row.docx_path = str(docx_path)
        doc_row.pdf_path = str(pdf_path)
        doc_row.status = "completed"
        await db.commit()
        return "completed"
    except Exception as exc:
        doc_row.status = "failed"
        doc_row.error_message = str(exc)
        await db.commit()
        return "failed"
