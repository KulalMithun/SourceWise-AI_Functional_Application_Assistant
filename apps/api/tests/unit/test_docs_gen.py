"""Unit tests for DOCX and PDF exporters and structured document edge cases."""

import contextlib
import re
import zlib
from pathlib import Path

from app.docs_gen.docx_renderer import render_docx
from app.docs_gen.model import DocEvidenceItem, DocSection, DocTable, StructuredDocument
from app.docs_gen.pdf_renderer import WeasyPrintPdfRenderer
from docx import Document as DocxDocument


def _extract_pdf_searchable_bytes(raw: bytes) -> bytes:
    """Return raw PDF bytes concatenated with any zlib-compressed PDF streams."""
    chunks = [raw]
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
        with contextlib.suppress(zlib.error):
            chunks.append(zlib.decompress(match.group(1)))
    return b"\n".join(chunks)


def test_render_docx_and_pdf_handle_empty_subtitle_and_tables(tmp_path: Path) -> None:
    """Verify DOCX and PDF render cleanly even when subtitle is empty and tables are populated."""
    doc_model = StructuredDocument(
        title="Order Approval Guide",
        subtitle="",
        project_name="ERP Sample",
        template="functional_help_guide",
        commit_sha="abc12345",
        sections=[
            DocSection(
                heading="Overview",
                paragraphs=["Purchase orders require finance sign-off above threshold."],
                bullets=["Manager approves first tier", "Finance approves second tier"],
                tables=[
                    DocTable(
                        headers=["Role", "Scope"],
                        rows=[["Manager", "Department PO"], ["Finance", "High-value PO"]],
                    )
                ],
                diagram_mermaid="flowchart LR\n  Draft --> Approved",
            )
        ],
        evidence_appendix=[
            DocEvidenceItem(
                item_title="Approval Threshold",
                file_path="app/services/po.py",
                line_range="10-25",
                snippet="def approve_po(): pass",
            )
        ],
    )

    docx_path = tmp_path / "out.docx"
    pdf_path = tmp_path / "out.pdf"
    render_docx(doc_model, docx_path)
    WeasyPrintPdfRenderer().render(doc_model, pdf_path)

    assert docx_path.exists()
    parsed = DocxDocument(str(docx_path))
    full_text = "\n".join(p.text for p in parsed.paragraphs)
    assert "Order Approval Guide" in full_text
    assert "Table of Contents" in full_text
    assert "Evidence Appendix" in full_text
    assert len(parsed.tables) == 2  # section table + evidence appendix table

    pdf_bytes = pdf_path.read_bytes()
    assert pdf_bytes.startswith(b"%PDF")
    assert b"%%EOF" in pdf_bytes[-128:]


def test_render_pdf_uses_bundled_dejavu_fonts_for_unicode(tmp_path: Path) -> None:
    """Verify bundled TTF fonts allow cross-platform PDF rendering with Unicode symbols."""
    doc_model = StructuredDocument(
        title="Currency & Tax Rules (€ / £ / ¥)",
        subtitle="Cross-platform typography verification",
        project_name="Global ERP",
        template="business_rules_catalog",
        commit_sha="abc12345",
        sections=[
            DocSection(
                heading="Threshold",
                paragraphs=["Approvals trigger above €5,000 or £4,500."],
            )
        ],
    )
    pdf_path = tmp_path / "unicode.pdf"
    WeasyPrintPdfRenderer().render(doc_model, pdf_path)
    raw = pdf_path.read_bytes()
    assert raw.startswith(b"%PDF")
    searchable = _extract_pdf_searchable_bytes(raw)
    assert b"SourceWiseSans" in searchable or b"DejaVuSans" in searchable
