"""Tests for scripts/print_versions.py lockfile reading and README drift check."""

from scripts.print_versions import build_version_rows, check_or_update_readme


def test_build_version_rows_reads_key_components() -> None:
    rows = dict((comp, ver) for comp, ver, _ in build_version_rows())
    for expected in (
        "Python",
        "Node.js",
        "Next.js",
        "React",
        "FastAPI",
        "SQLAlchemy",
        "Alembic",
        "Pydantic",
        "PostgreSQL + pgvector (DB)",
        "pgvector (Python)",
        "Redis (Server)",
        "Arq",
        "tree-sitter",
        "Tailwind CSS",
        "Anthropic SDK",
        "OpenAI SDK",
        "WeasyPrint (Linux PDF)",
        "fpdf2 (PDF fallback)",
        "python-docx (DOCX)",
        "API Docker base image",
        "Web Docker base image",
    ):
        assert expected in rows
        assert rows[expected] != "unspecified"


def test_readme_version_table_matches_lockfiles() -> None:
    assert check_or_update_readme(write=False) is True
