"""Unified structured document model driving both DOCX and PDF exporters."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

DocumentTemplate = Literal[
    "functional_help_guide",
    "module_spec",
    "role_permission_matrix",
    "business_rules_catalog",
    "project_overview",
]


class DocTable(BaseModel):
    headers: list[str]
    rows: list[list[str]]


class DocEvidenceItem(BaseModel):
    item_title: str
    file_path: str
    line_range: str
    snippet: str


class DocSection(BaseModel):
    heading: str
    paragraphs: list[str] = Field(default_factory=list)
    bullets: list[str] = Field(default_factory=list)
    tables: list[DocTable] = Field(default_factory=list)
    diagram_mermaid: str | None = None


class StructuredDocument(BaseModel):
    title: str
    subtitle: str
    project_name: str
    template: DocumentTemplate
    commit_sha: str
    generated_at: str = Field(
        default_factory=lambda: datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    )
    sections: list[DocSection] = Field(default_factory=list)
    evidence_appendix: list[DocEvidenceItem] = Field(default_factory=list)
