"""Plugin interface for framework-aware code extractors."""

from typing import Protocol

from tree_sitter import Tree

from app.analysis.models import ParsedFileResult


class CodeExtractor(Protocol):
    """Protocol implemented by framework-aware and generic fallback extractors."""

    name: str

    def supports(self, *, file_path: str, language: str, content: str) -> bool:
        """Return True if this extractor handles the given file and framework."""
        ...

    def extract(
        self,
        *,
        file_path: str,
        language: str,
        module_name: str,
        content: str,
        tree: Tree | None,
    ) -> ParsedFileResult:
        """Extract symbols, routes, entities, guards, UI calls, imports, and AST chunks."""
        ...
