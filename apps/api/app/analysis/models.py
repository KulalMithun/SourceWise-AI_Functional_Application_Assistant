"""Structured data models produced by tree-sitter parsing and framework extractors."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ExtractedSymbol:
    name: str
    qualified_name: str
    kind: str  # function | class | method | component | interface
    signature: str | None
    docstring: str | None
    line_start: int
    line_end: int
    calls: tuple[str, ...] = ()
    decorators: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExtractedRoute:
    method: str
    path: str
    handler_name: str
    line_start: int
    line_end: int
    guards: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExtractedEntity:
    name: str
    fields: tuple[str, ...]
    relationships: tuple[str, ...]
    line_start: int
    line_end: int


@dataclass(frozen=True)
class ExtractedPermissionGuard:
    guard_name: str
    target_symbol: str
    roles_or_permissions: tuple[str, ...]
    line_start: int
    line_end: int


@dataclass(frozen=True)
class ExtractedUIApiCall:
    component_name: str
    http_method: str
    endpoint_path: str
    line_start: int
    line_end: int


@dataclass(frozen=True)
class ExtractedChunk:
    chunk_index: int
    symbol_name: str | None
    content: str
    line_start: int
    line_end: int


@dataclass
class ParsedFileResult:
    file_path: str
    language: str
    framework: str | None
    module_name: str
    is_fallback_parsed: bool
    imports: list[str] = field(default_factory=list)
    symbols: list[ExtractedSymbol] = field(default_factory=list)
    routes: list[ExtractedRoute] = field(default_factory=list)
    entities: list[ExtractedEntity] = field(default_factory=list)
    permission_guards: list[ExtractedPermissionGuard] = field(default_factory=list)
    ui_api_calls: list[ExtractedUIApiCall] = field(default_factory=list)
    chunks: list[ExtractedChunk] = field(default_factory=list)
