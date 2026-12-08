"""HTML-to-PDF exporter via WeasyPrint with pure-Python FPDF2 fallback when native libs absent."""

import html
from pathlib import Path
from typing import Protocol

from fpdf import FPDF
from fpdf.enums import WrapMode

from app.core.logging import get_logger
from app.docs_gen.model import StructuredDocument

logger = get_logger(__name__)


FONTS_DIR = Path(__file__).resolve().parent / "fonts"


def _bundled_font_css() -> str:
    sans_reg = FONTS_DIR / "DejaVuSans.ttf"
    sans_bold = FONTS_DIR / "DejaVuSans-Bold.ttf"
    mono_reg = FONTS_DIR / "DejaVuSansMono.ttf"
    rules: list[str] = []
    if sans_reg.exists():
        rules.append(
            f"@font-face {{ font-family: 'SourceWiseSans'; font-weight: 400; "
            f"src: url('{sans_reg.as_uri()}'); }}"
        )
    if sans_bold.exists():
        rules.append(
            f"@font-face {{ font-family: 'SourceWiseSans'; font-weight: 600; "
            f"src: url('{sans_bold.as_uri()}'); }}"
        )
    if mono_reg.exists():
        rules.append(
            f"@font-face {{ font-family: 'SourceWiseMono'; font-weight: 400; "
            f"src: url('{mono_reg.as_uri()}'); }}"
        )
    return "\n  ".join(rules)


class PdfRenderer(Protocol):
    """Interface for rendering a StructuredDocument to a PDF file."""

    def render(self, doc_model: StructuredDocument, output_path: Path) -> Path: ...


def build_document_html(doc_model: StructuredDocument) -> str:
    """Render StructuredDocument to clean print-ready HTML."""
    toc_items = "".join(
        f"<li>{idx}. {html.escape(sec.heading)}</li>"
        for idx, sec in enumerate(doc_model.sections, start=1)
    )
    sections_html: list[str] = []
    for sec in doc_model.sections:
        parts = [f"<h2>{html.escape(sec.heading)}</h2>"]
        for p in sec.paragraphs:
            parts.append(f"<p>{html.escape(p)}</p>")
        if sec.bullets:
            lis = "".join(f"<li>{html.escape(b)}</li>" for b in sec.bullets)
            parts.append(f"<ul>{lis}</ul>")
        for tbl in sec.tables:
            if not tbl.headers:
                continue
            ths = "".join(f"<th>{html.escape(h)}</th>" for h in tbl.headers)
            trs = "".join(
                "<tr>"
                + "".join(
                    f"<td>{html.escape(row[i] if i < len(row) else '')}</td>"
                    for i in range(len(tbl.headers))
                )
                + "</tr>"
                for row in tbl.rows
            )
            parts.append(f"<table><thead><tr>{ths}</tr></thead><tbody>{trs}</tbody></table>")
        if sec.diagram_mermaid:
            parts.append(
                f"<h3>Workflow Diagram (Mermaid)</h3><pre>{html.escape(sec.diagram_mermaid)}</pre>"
            )
        sections_html.append("\n".join(parts))

    ev_rows = "".join(
        f"<tr><td>{html.escape(e.item_title)}</td><td>{html.escape(e.file_path)}</td>"
        f"<td>{html.escape(e.line_range)}</td><td><code>{html.escape(e.snippet[:120])}</code></td></tr>"
        for e in doc_model.evidence_appendix
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{html.escape(doc_model.title)}</title>
<style>
  @page {{ size: A4; margin: 20mm; }}
  {_bundled_font_css()}
  body {{
    font-family: 'SourceWiseSans', sans-serif;
    color: #0F172A; font-size: 11pt; line-height: 1.5;
  }}
  .cover {{ page-break-after: always; padding-top: 40mm; }}
  .cover h1 {{ font-size: 24pt; color: #0F172A; margin-bottom: 8px; }}
  .meta {{ color: #475569; font-size: 10pt; margin-top: 16px; }}
  .toc {{ page-break-after: always; }}
  h2 {{ font-size: 15pt; border-bottom: 1px solid #E2E8F0; padding-bottom: 4px; margin-top: 24px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0; font-size: 9.5pt; }}
  th, td {{
    border: 1px solid #CBD5E1; padding: 6px 8px;
    text-align: left; vertical-align: top;
  }}
  th {{ background: #F8FAFC; font-weight: 600; }}
  pre, code {{
    font-family: 'SourceWiseMono', monospace;
  }}
  pre {{
    background: #F8FAFC; border: 1px solid #E2E8F0;
    padding: 10px; font-size: 8.5pt; white-space: pre-wrap;
  }}
</style>
</head>
<body>
  <div class="cover">
    <h1>{html.escape(doc_model.title)}</h1>
    <p>{html.escape(doc_model.subtitle)}</p>
    <div class="meta">
      <div>Project: {html.escape(doc_model.project_name)}</div>
      <div>
        Generated from commit {html.escape(doc_model.commit_sha)}
        on {html.escape(doc_model.generated_at)}
      </div>
    </div>
  </div>
  <div class="toc">
    <h2>Table of Contents</h2>
    <ul>{toc_items}<li>{len(doc_model.sections) + 1}. Evidence Appendix</li></ul>
  </div>
  {''.join(sections_html)}
  <div style="page-break-before: always;">
    <h2>Evidence Appendix</h2>
    <table>
      <thead><tr><th>Item</th><th>File Path</th><th>Lines</th><th>Snippet</th></tr></thead>
      <tbody>{ev_rows}</tbody>
    </table>
  </div>
</body>
</html>"""


class WeasyPrintPdfRenderer:
    """Primary HTML-to-PDF renderer using WeasyPrint with pure-Python FPDF2 fallback."""

    def render(self, doc_model: StructuredDocument, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        html_str = build_document_html(doc_model)
        try:
            from weasyprint import HTML

            HTML(string=html_str).write_pdf(str(output_path))
            return output_path
        except Exception as exc:
            logger.warning("weasyprint_unavailable_falling_back_to_fpdf2", error=str(exc))
            return _render_with_fpdf2(doc_model, output_path)


def _safe_text(text: str, *, unicode_enabled: bool) -> str:
    if unicode_enabled:
        return text
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _mc(pdf: FPDF, height: float, text: str, *, unicode_enabled: bool) -> None:
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(
        pdf.epw,
        height,
        _safe_text(text, unicode_enabled=unicode_enabled),
        wrapmode=WrapMode.CHAR,
    )


def _render_with_fpdf2(doc_model: StructuredDocument, output_path: Path) -> Path:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)

    sans_reg = FONTS_DIR / "DejaVuSans.ttf"
    sans_bold = FONTS_DIR / "DejaVuSans-Bold.ttf"
    mono_reg = FONTS_DIR / "DejaVuSansMono.ttf"
    unicode_fonts = sans_reg.exists() and sans_bold.exists() and mono_reg.exists()
    if unicode_fonts:
        pdf.add_font("SourceWiseSans", "", str(sans_reg))
        pdf.add_font("SourceWiseSans", "B", str(sans_bold))
        pdf.add_font("SourceWiseMono", "", str(mono_reg))
        sans_family = "SourceWiseSans"
        mono_family = "SourceWiseMono"
    else:
        sans_family = "Helvetica"
        mono_family = "Courier"

    pdf.add_page()
    pdf.set_font(sans_family, "B", 20)
    _mc(pdf, 10, doc_model.title, unicode_enabled=unicode_fonts)
    pdf.ln(4)
    pdf.set_font(sans_family, "", 12)
    _mc(pdf, 7, doc_model.subtitle, unicode_enabled=unicode_fonts)
    pdf.ln(6)
    pdf.set_font(sans_family, "", 10)
    _mc(pdf, 6, f"Project: {doc_model.project_name}", unicode_enabled=unicode_fonts)
    _mc(
        pdf,
        6,
        f"Generated from commit {doc_model.commit_sha} on {doc_model.generated_at}",
        unicode_enabled=unicode_fonts,
    )

    pdf.add_page()
    pdf.set_font(sans_family, "B", 14)
    _mc(pdf, 8, "Table of Contents", unicode_enabled=unicode_fonts)
    pdf.set_font(sans_family, "", 10)
    for idx, sec in enumerate(doc_model.sections, start=1):
        _mc(pdf, 6, f"{idx}. {sec.heading}", unicode_enabled=unicode_fonts)
    _mc(pdf, 6, f"{len(doc_model.sections) + 1}. Evidence Appendix", unicode_enabled=unicode_fonts)

    for sec in doc_model.sections:
        pdf.add_page()
        pdf.set_font(sans_family, "B", 14)
        _mc(pdf, 8, sec.heading, unicode_enabled=unicode_fonts)
        pdf.ln(2)
        pdf.set_font(sans_family, "", 10)
        for p in sec.paragraphs:
            _mc(pdf, 6, p, unicode_enabled=unicode_fonts)
            pdf.ln(2)
        for b in sec.bullets:
            _mc(pdf, 6, f"- {b}", unicode_enabled=unicode_fonts)
        for tbl in sec.tables:
            if tbl.headers:
                pdf.ln(2)
                pdf.set_font(sans_family, "B", 9)
                _mc(pdf, 5, " | ".join(tbl.headers), unicode_enabled=unicode_fonts)
                pdf.set_font(sans_family, "", 9)
                for row in tbl.rows:
                    _mc(pdf, 5, " | ".join(row), unicode_enabled=unicode_fonts)
        if sec.diagram_mermaid:
            pdf.ln(3)
            pdf.set_font(mono_family, "", 8)
            _mc(pdf, 5, sec.diagram_mermaid, unicode_enabled=unicode_fonts)

    pdf.add_page()
    pdf.set_font(sans_family, "B", 14)
    _mc(pdf, 8, "Evidence Appendix", unicode_enabled=unicode_fonts)
    pdf.set_font(sans_family, "", 9)
    for ev in doc_model.evidence_appendix:
        _mc(
            pdf,
            5,
            f"[{ev.file_path}:{ev.line_range}] {ev.item_title}: {ev.snippet[:100]}",
            unicode_enabled=unicode_fonts,
        )

    pdf.output(str(output_path))
    return output_path
