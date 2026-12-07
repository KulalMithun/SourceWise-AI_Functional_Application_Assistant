"""Multi-language tree-sitter parser wrapper with graceful generic fallback."""

from functools import lru_cache
from pathlib import PurePosixPath

import tree_sitter_java
import tree_sitter_javascript
import tree_sitter_python
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser, Tree

_EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "jsx",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".java": "java",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".sql": "sql",
    ".md": "markdown",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
}


def detect_language(file_path: str) -> str:
    """Detect source language from file extension."""
    suffix = PurePosixPath(file_path).suffix.lower()
    return _EXTENSION_LANGUAGE_MAP.get(suffix, "text")


@lru_cache(maxsize=8)
def _get_ts_language(language: str) -> Language | None:
    if language == "python":
        return Language(tree_sitter_python.language())
    if language == "typescript":
        return Language(tree_sitter_typescript.language_typescript())
    if language == "tsx":
        return Language(tree_sitter_typescript.language_tsx())
    if language in {"javascript", "jsx"}:
        return Language(tree_sitter_javascript.language())
    if language == "java":
        return Language(tree_sitter_java.language())
    return None


def parse_ast(language: str, content: str) -> Tree | None:
    """Parse source text into a tree-sitter Tree if a grammar is available."""
    ts_lang = _get_ts_language(language)
    if ts_lang is None:
        return None
    parser = Parser(ts_lang)
    return parser.parse(content.encode("utf-8", errors="replace"))


def node_text(node: Node, source_bytes: bytes) -> str:
    """Decode UTF-8 slice corresponding to a tree-sitter AST node."""
    return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def walk_nodes(root: Node) -> list[Node]:
    """Return depth-first list of all AST nodes under root."""
    nodes: list[Node] = []
    stack: list[Node] = [root]
    while stack:
        current = stack.pop()
        nodes.append(current)
        stack.extend(reversed(current.children))
    return nodes
