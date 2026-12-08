"""DOCX exporter built from StructuredDocument using python-docx."""

from pathlib import Path

from docx import Document as DocxBuilder
from docx.shared import Pt

from app.docs_gen.model import StructuredDocument


def render_docx(doc_model: StructuredDocument, output_path: Path) -> Path:
    """Render a StructuredDocument into a styled Word (.docx) file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = DocxBuilder()
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "DejaVu Sans"
    normal_style.font.size = Pt(10.5)

    title_p = doc.add_heading(doc_model.title, level=0)
    title_p.alignment = 0
    sub_p = doc.add_paragraph(doc_model.subtitle)
    if sub_p.runs:
        sub_p.runs[0].italic = True
    doc.add_paragraph(f"Project: {doc_model.project_name}")
    doc.add_paragraph(f"Generated from commit {doc_model.commit_sha} on {doc_model.generated_at}")
    doc.add_page_break()

    doc.add_heading("Table of Contents", level=1)
    for idx, sec in enumerate(doc_model.sections, start=1):
        doc.add_paragraph(f"{idx}. {sec.heading}", style="List Number")
    doc.add_paragraph(f"{len(doc_model.sections) + 1}. Evidence Appendix")
    doc.add_page_break()

    for sec in doc_model.sections:
        doc.add_heading(sec.heading, level=1)
        for para in sec.paragraphs:
            doc.add_paragraph(para)
        for bullet in sec.bullets:
            doc.add_paragraph(bullet, style="List Bullet")
        for tbl in sec.tables:
            if not tbl.headers:
                continue
            table = doc.add_table(rows=1, cols=len(tbl.headers))
            table.style = "Table Grid"
            hdr_cells = table.rows[0].cells
            for idx, header in enumerate(tbl.headers):
                hdr_cells[idx].text = header
                if hdr_cells[idx].paragraphs and hdr_cells[idx].paragraphs[0].runs:
                    hdr_cells[idx].paragraphs[0].runs[0].bold = True
            for row_data in tbl.rows:
                row_cells = table.add_row().cells
                for idx in range(len(tbl.headers)):
                    row_cells[idx].text = row_data[idx] if idx < len(row_data) else ""
            doc.add_paragraph("")
        if sec.diagram_mermaid:
            doc.add_heading("Workflow Diagram (Mermaid)", level=2)
            diag_p = doc.add_paragraph(sec.diagram_mermaid)
            if diag_p.runs:
                diag_p.runs[0].font.name = "DejaVu Sans Mono"
                diag_p.runs[0].font.size = Pt(9)

    doc.add_page_break()
    doc.add_heading("Evidence Appendix", level=1)
    doc.add_paragraph(
        f"All statements above trace to commit {doc_model.commit_sha}. "
        "Below are the referenced source locations:"
    )
    if doc_model.evidence_appendix:
        ev_table = doc.add_table(rows=1, cols=4)
        ev_table.style = "Table Grid"
        for i, h in enumerate(["Item", "File Path", "Lines", "Snippet"]):
            ev_table.rows[0].cells[i].text = h
        for ev in doc_model.evidence_appendix:
            rc = ev_table.add_row().cells
            rc[0].text = ev.item_title[:80]
            rc[1].text = ev.file_path
            rc[2].text = ev.line_range
            rc[3].text = ev.snippet[:120]

    doc.save(str(output_path))
    return output_path
