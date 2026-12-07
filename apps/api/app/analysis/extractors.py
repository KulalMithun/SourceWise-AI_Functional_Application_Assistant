"""Framework-aware extractors (FastAPI/Django, Express/NestJS/React, Spring Boot) + fallback."""

import re

from tree_sitter import Node, Tree

from app.analysis.base import CodeExtractor
from app.analysis.models import (
    ExtractedChunk,
    ExtractedEntity,
    ExtractedPermissionGuard,
    ExtractedRoute,
    ExtractedSymbol,
    ExtractedUIApiCall,
    ParsedFileResult,
)
from app.analysis.ts_parser import node_text, parse_ast, walk_nodes

_FASTAPI_ROUTE_RE = re.compile(
    r"@(?:\w+)\.(get|post|put|patch|delete)\(\s*['\"]([^'\"]+)['\"]", re.IGNORECASE
)
_ROUTER_PREFIX_RE = re.compile(r"APIRouter\([^)]*prefix\s*=\s*['\"]([^'\"]+)['\"]")
_DJANGO_PATH_RE = re.compile(r"(?:path|re_path)\(\s*['\"]([^'\"]+)['\"]\s*,\s*([A-Za-z0-9_.]+)")
_ROLE_ARG_RE = re.compile(r"(?:Role\.|['\"])([A-Z][A-Z0-9_]{2,})(?:['\"])?")
_EXPRESS_ROUTE_RE = re.compile(
    r"(?:router|app)\.(get|post|put|patch|delete)\(\s*['\"]([^'\"]+)['\"]([^;{\n]*)",
    re.IGNORECASE,
)
_NEST_ROUTE_RE = re.compile(r"@(Get|Post|Put|Patch|Delete)\(\s*(?:['\"]([^'\"]*)['\"])?\s*\)")
_NEST_CTRL_RE = re.compile(r"@Controller\(\s*(?:['\"]([^'\"]*)['\"])?\s*\)")
_FETCH_CALL_RE = re.compile(
    r"fetch\(\s*[`'\"]([^`'\"]+)[`'\"](?:\s*,\s*\{[^}]*method\s*:\s*['\"]([A-Z]+)['\"])?",
    re.DOTALL,
)
_AXIOS_CALL_RE = re.compile(
    r"axios\.(get|post|put|patch|delete)\(\s*[`'\"]([^`'\"]+)[`'\"]", re.IGNORECASE
)
_SPRING_CLASS_MAP_RE = re.compile(r"@RequestMapping\(\s*(?:value\s*=\s*)?['\"]([^'\"]+)['\"]")
_SPRING_METHOD_MAP_RE = re.compile(
    r"@(GetMapping|PostMapping|PutMapping|PatchMapping|DeleteMapping|RequestMapping)"
    r"(?:\(\s*(?:value\s*=\s*)?['\"]([^'\"]*)['\"])?"
)
_SPRING_PREAUTH_RE = re.compile(r"@PreAuthorize\(\s*(['\"])(.*?)\1\s*\)")


def _extract_calls_from_node(node: Node, source_bytes: bytes) -> tuple[str, ...]:
    calls: list[str] = []
    for child in walk_nodes(node):
        if child.type in {"call", "call_expression", "method_invocation"}:
            target = child.child_by_field_name("function") or child.child_by_field_name("name")
            if target is None and child.children:
                target = child.children[0]
            if target is not None:
                name = node_text(target, source_bytes).strip()
                short = name.split(".")[-1].split("(")[0].strip()
                if short and short not in calls and len(short) <= 80:
                    calls.append(short)
    return tuple(calls[:25])


def _fallback_line_chunks(content: str, window_lines: int = 80) -> list[ExtractedChunk]:
    lines = content.splitlines()
    if not lines:
        return []
    chunks: list[ExtractedChunk] = []
    idx = 0
    chunk_idx = 0
    while idx < len(lines):
        end = min(len(lines), idx + window_lines)
        snippet = "\n".join(lines[idx:end])
        chunks.append(
            ExtractedChunk(
                chunk_index=chunk_idx,
                symbol_name=None,
                content=snippet,
                line_start=idx + 1,
                line_end=end,
            )
        )
        idx = end
        chunk_idx += 1
    return chunks


def _build_chunks_from_symbols(
    content: str, symbols: list[ExtractedSymbol]
) -> list[ExtractedChunk]:
    lines = content.splitlines()
    if not symbols:
        return _fallback_line_chunks(content)
    chunks: list[ExtractedChunk] = []
    for idx, sym in enumerate(symbols):
        if sym.kind == "method":
            # Class chunk already covers methods unless class is omitted; keep methods for precision
            pass
        snippet = "\n".join(lines[sym.line_start - 1 : sym.line_end])
        if snippet.strip():
            chunks.append(
                ExtractedChunk(
                    chunk_index=idx,
                    symbol_name=sym.qualified_name,
                    content=snippet,
                    line_start=sym.line_start,
                    line_end=sym.line_end,
                )
            )
    return chunks or _fallback_line_chunks(content)


class PythonWebExtractor:
    """Framework-aware extractor for Python (FastAPI, Django, SQLAlchemy, Pydantic/dataclasses)."""

    name = "python-web"

    def supports(self, *, file_path: str, language: str, content: str) -> bool:
        _ = (file_path, content)
        return language == "python"

    def extract(
        self,
        *,
        file_path: str,
        language: str,
        module_name: str,
        content: str,
        tree: Tree | None,
    ) -> ParsedFileResult:
        framework = "python"
        if "fastapi" in content or "APIRouter" in content:
            framework = "fastapi"
        elif "django" in content or "models.Model" in content:
            framework = "django"

        result = ParsedFileResult(
            file_path=file_path,
            language=language,
            framework=framework,
            module_name=module_name,
            is_fallback_parsed=(tree is None),
        )
        if tree is None:
            result.chunks = _fallback_line_chunks(content)
            return result

        source_bytes = content.encode("utf-8", errors="replace")
        lines = content.splitlines()
        prefix_match = _ROUTER_PREFIX_RE.search(content)
        route_prefix = prefix_match.group(1).rstrip("/") if prefix_match else ""

        # Imports
        for node in walk_nodes(tree.root_node):
            if node.type == "import_statement":
                txt = node_text(node, source_bytes)
                result.imports.append(txt.replace("import ", "").strip())
            elif node.type == "import_from_statement":
                mod_node = node.child_by_field_name("module_name")
                if mod_node is not None:
                    result.imports.append(node_text(mod_node, source_bytes).strip())

        # Functions and classes
        self._extract_python_symbols(
            root=tree.root_node,
            source_bytes=source_bytes,
            lines=lines,
            route_prefix=route_prefix,
            result=result,
        )

        # Django urlpatterns
        for m in _DJANGO_PATH_RE.finditer(content):
            line_no = content[: m.start()].count("\n") + 1
            result.routes.append(
                ExtractedRoute(
                    method="ANY",
                    path="/" + m.group(1).lstrip("/"),
                    handler_name=m.group(2),
                    line_start=line_no,
                    line_end=line_no,
                )
            )

        result.chunks = _build_chunks_from_symbols(content, result.symbols)
        return result

    def _extract_python_symbols(
        self,
        *,
        root: Node,
        source_bytes: bytes,
        lines: list[str],
        route_prefix: str,
        result: ParsedFileResult,
    ) -> None:
        def visit(node: Node, class_ctx: str | None = None) -> None:
            actual = node
            decorators: list[str] = []
            if node.type == "decorated_definition":
                for child in node.children:
                    if child.type == "decorator":
                        decorators.append(node_text(child, source_bytes).strip())
                    elif child.type in {"function_definition", "class_definition"}:
                        actual = child

            if actual.type == "function_definition":
                name_node = actual.child_by_field_name("name")
                if name_node is not None:
                    name = node_text(name_node, source_bytes)
                    qname = f"{class_ctx}.{name}" if class_ctx else name
                    line_start = node.start_point[0] + 1
                    line_end = node.end_point[0] + 1
                    sig = lines[actual.start_point[0]].strip()
                    calls = _extract_calls_from_node(actual, source_bytes)
                    docstring = self._python_docstring(actual, source_bytes)
                    result.symbols.append(
                        ExtractedSymbol(
                            name=name,
                            qualified_name=qname,
                            kind="method" if class_ctx else "function",
                            signature=sig,
                            docstring=docstring,
                            line_start=line_start,
                            line_end=line_end,
                            calls=calls,
                            decorators=tuple(decorators),
                        )
                    )
                    self._check_python_decorators(
                        decorators=decorators,
                        sig=sig,
                        target_symbol=qname,
                        line_start=line_start,
                        line_end=line_end,
                        route_prefix=route_prefix,
                        result=result,
                    )
                return

            if actual.type == "class_definition":
                name_node = actual.child_by_field_name("name")
                if name_node is not None:
                    cname = node_text(name_node, source_bytes)
                    line_start = node.start_point[0] + 1
                    line_end = node.end_point[0] + 1
                    sig = lines[actual.start_point[0]].strip()
                    docstring = self._python_docstring(actual, source_bytes)
                    result.symbols.append(
                        ExtractedSymbol(
                            name=cname,
                            qualified_name=cname,
                            kind="class",
                            signature=sig,
                            docstring=docstring,
                            line_start=line_start,
                            line_end=line_end,
                            decorators=tuple(decorators),
                        )
                    )
                    self._maybe_extract_python_entity(
                        cname=cname,
                        sig=sig,
                        decorators=decorators,
                        class_node=actual,
                        source_bytes=source_bytes,
                        line_start=line_start,
                        line_end=line_end,
                        result=result,
                    )
                    body = actual.child_by_field_name("body")
                    if body is not None:
                        for child in body.children:
                            visit(child, class_ctx=cname)
                return

            for child in node.children:
                visit(child, class_ctx=class_ctx)

        visit(root)

    @staticmethod
    def _python_docstring(fn_or_cls: Node, source_bytes: bytes) -> str | None:
        body = fn_or_cls.child_by_field_name("body")
        if body is None or not body.children:
            return None
        first = body.children[0]
        if first.type == "expression_statement" and first.children:
            expr = first.children[0]
            if expr.type == "string":
                return node_text(expr, source_bytes).strip("\"' \n")
        return None

    @staticmethod
    def _check_python_decorators(
        *,
        decorators: list[str],
        sig: str,
        target_symbol: str,
        line_start: int,
        line_end: int,
        route_prefix: str,
        result: ParsedFileResult,
    ) -> None:
        guards: list[str] = []
        for dec in decorators:
            if any(k in dec.lower() for k in ("role", "perm", "auth", "guard", "login_required")):
                roles = tuple(_ROLE_ARG_RE.findall(dec))
                guards.append(dec)
                result.permission_guards.append(
                    ExtractedPermissionGuard(
                        guard_name=dec.split("(")[0].lstrip("@"),
                        target_symbol=target_symbol,
                        roles_or_permissions=roles,
                        line_start=line_start,
                        line_end=line_end,
                    )
                )
        if "Depends(" in sig:
            for dep in re.findall(r"Depends\(\s*([A-Za-z0-9_]+)\s*\)", sig):
                guards.append(f"Depends({dep})")
                if any(k in dep.lower() for k in ("auth", "admin", "role", "user", "perm")):
                    result.permission_guards.append(
                        ExtractedPermissionGuard(
                            guard_name=f"Depends({dep})",
                            target_symbol=target_symbol,
                            roles_or_permissions=(dep,),
                            line_start=line_start,
                            line_end=line_end,
                        )
                    )

        for dec in decorators:
            m = _FASTAPI_ROUTE_RE.search(dec)
            if m:
                full_path = f"{route_prefix}{m.group(2)}" if route_prefix else m.group(2)
                result.routes.append(
                    ExtractedRoute(
                        method=m.group(1).upper(),
                        path=full_path,
                        handler_name=target_symbol,
                        line_start=line_start,
                        line_end=line_end,
                        guards=tuple(guards),
                    )
                )

    @staticmethod
    def _maybe_extract_python_entity(
        *,
        cname: str,
        sig: str,
        decorators: list[str],
        class_node: Node,
        source_bytes: bytes,
        line_start: int,
        line_end: int,
        result: ParsedFileResult,
    ) -> None:
        is_entity = any(base in sig for base in ("Base", "Model", "BaseModel", "SQLModel")) or any(
            "dataclass" in d for d in decorators
        )
        if not is_entity:
            return
        fields: list[str] = []
        rels: list[str] = []
        body = class_node.child_by_field_name("body")
        if body is not None:
            for stmt in walk_nodes(body):
                if stmt.type == "assignment":
                    txt = node_text(stmt, source_bytes).strip()
                    fname = txt.split(":")[0].split("=")[0].strip()
                    if (
                        fname
                        and not fname.startswith("_")
                        and len(fname) <= 64
                        and fname not in fields
                    ):
                        fields.append(fname)
                    if "ForeignKey(" in txt or "relationship(" in txt or "ForeignKey" in txt:
                        rels.append(txt[:120])
                elif stmt.type == "type":
                    pass
        # Also inspect annotated attributes in dataclasses/Pydantic
        for line in node_text(class_node, source_bytes).splitlines()[1:]:
            stripped = line.strip()
            if ":" in stripped and not stripped.startswith(("def ", "@", "#", "class ")):
                fname = stripped.split(":", 1)[0].strip()
                if fname and fname.isidentifier() and fname not in fields:
                    fields.append(fname)
        result.entities.append(
            ExtractedEntity(
                name=cname,
                fields=tuple(fields[:30]),
                relationships=tuple(rels[:15]),
                line_start=line_start,
                line_end=line_end,
            )
        )


class TypeScriptReactExtractor:
    """Framework-aware extractor for Express, NestJS, React, and Next.js."""

    name = "ts-js-web"

    def supports(self, *, file_path: str, language: str, content: str) -> bool:
        _ = (file_path, content)
        return language in {"typescript", "tsx", "javascript", "jsx"}

    def extract(
        self,
        *,
        file_path: str,
        language: str,
        module_name: str,
        content: str,
        tree: Tree | None,
    ) -> ParsedFileResult:
        framework = "node"
        if "react" in content.lower() or language in {"tsx", "jsx"}:
            framework = "react-nextjs"
        elif "@Controller(" in content or "@Injectable(" in content:
            framework = "nestjs"
        elif "express" in content:
            framework = "express"

        result = ParsedFileResult(
            file_path=file_path,
            language=language,
            framework=framework,
            module_name=module_name,
            is_fallback_parsed=(tree is None),
        )
        if tree is None:
            result.chunks = _fallback_line_chunks(content)
            return result

        source_bytes = content.encode("utf-8", errors="replace")
        lines = content.splitlines()

        for node in walk_nodes(tree.root_node):
            if node.type == "import_statement":
                src = node.child_by_field_name("source")
                if src is not None:
                    result.imports.append(node_text(src, source_bytes).strip("\"'"))
            elif node.type in {"function_declaration", "class_declaration", "method_definition"}:
                name_node = node.child_by_field_name("name")
                if name_node is not None:
                    name = node_text(name_node, source_bytes)
                    kind = (
                        "class"
                        if node.type == "class_declaration"
                        else (
                            "component"
                            if name[:1].isupper() and language in {"tsx", "jsx"}
                            else "function"
                        )
                    )
                    line_start = node.start_point[0] + 1
                    line_end = node.end_point[0] + 1
                    calls = _extract_calls_from_node(node, source_bytes)
                    result.symbols.append(
                        ExtractedSymbol(
                            name=name,
                            qualified_name=name,
                            kind=kind,
                            signature=lines[node.start_point[0]].strip(),
                            docstring=None,
                            line_start=line_start,
                            line_end=line_end,
                            calls=calls,
                        )
                    )
                    # Extract UI -> API calls inside component/function
                    fn_src = node_text(node, source_bytes)
                    for fm in _FETCH_CALL_RE.finditer(fn_src):
                        call_line = line_start + fn_src[: fm.start()].count("\n")
                        result.ui_api_calls.append(
                            ExtractedUIApiCall(
                                component_name=name,
                                http_method=(fm.group(2) or "GET").upper(),
                                endpoint_path=fm.group(1),
                                line_start=call_line,
                                line_end=call_line,
                            )
                        )
                    for am in _AXIOS_CALL_RE.finditer(fn_src):
                        call_line = line_start + fn_src[: am.start()].count("\n")
                        result.ui_api_calls.append(
                            ExtractedUIApiCall(
                                component_name=name,
                                http_method=am.group(1).upper(),
                                endpoint_path=am.group(2),
                                line_start=call_line,
                                line_end=call_line,
                            )
                        )

        # Express routes
        for m in _EXPRESS_ROUTE_RE.finditer(content):
            line_no = content[: m.start()].count("\n") + 1
            args_tail = m.group(3)
            guards = tuple(
                g.strip()
                for g in args_tail.split(",")
                if g.strip()
                and "(" not in g
                and ")" not in g
                and "=>" not in g
                and g.strip() not in {"req", "res", "next"}
            )
            result.routes.append(
                ExtractedRoute(
                    method=m.group(1).upper(),
                    path=m.group(2),
                    handler_name=f"{m.group(1).upper()} {m.group(2)}",
                    line_start=line_no,
                    line_end=line_no,
                    guards=guards,
                )
            )
            for guard in guards:
                if any(k in guard.lower() for k in ("role", "auth", "guard", "perm")):
                    result.permission_guards.append(
                        ExtractedPermissionGuard(
                            guard_name=guard,
                            target_symbol=f"{m.group(1).upper()} {m.group(2)}",
                            roles_or_permissions=(guard,),
                            line_start=line_no,
                            line_end=line_no,
                        )
                    )

        # NestJS routes
        ctrl_match = _NEST_CTRL_RE.search(content)
        ctrl_prefix = (
            "/" + ctrl_match.group(1).strip("/") if ctrl_match and ctrl_match.group(1) else ""
        )
        for nm in _NEST_ROUTE_RE.finditer(content):
            line_no = content[: nm.start()].count("\n") + 1
            sub_path = (nm.group(2) or "").lstrip("/")
            full_path = f"{ctrl_prefix}/{sub_path}".rstrip("/") or "/"
            result.routes.append(
                ExtractedRoute(
                    method=nm.group(1).upper(),
                    path=full_path,
                    handler_name=f"Nest@{nm.group(1)}({full_path})",
                    line_start=line_no,
                    line_end=line_no,
                )
            )

        result.chunks = _build_chunks_from_symbols(content, result.symbols)
        return result


class SpringBootExtractor:
    """Framework-aware extractor for Java Spring Boot controllers, services, and JPA entities."""

    name = "spring-boot"

    def supports(self, *, file_path: str, language: str, content: str) -> bool:
        _ = (file_path, content)
        return language == "java"

    def extract(
        self,
        *,
        file_path: str,
        language: str,
        module_name: str,
        content: str,
        tree: Tree | None,
    ) -> ParsedFileResult:
        framework = "spring-boot" if "springframework" in content else "java"
        result = ParsedFileResult(
            file_path=file_path,
            language=language,
            framework=framework,
            module_name=module_name,
            is_fallback_parsed=(tree is None),
        )
        if tree is None:
            result.chunks = _fallback_line_chunks(content)
            return result

        source_bytes = content.encode("utf-8", errors="replace")
        lines = content.splitlines()
        class_prefix_m = _SPRING_CLASS_MAP_RE.search(content)
        class_prefix = class_prefix_m.group(1).rstrip("/") if class_prefix_m else ""

        for node in walk_nodes(tree.root_node):
            if node.type == "import_declaration":
                result.imports.append(
                    node_text(node, source_bytes).replace("import ", "").rstrip(";").strip()
                )
            elif node.type == "class_declaration":
                name_node = node.child_by_field_name("name")
                if name_node is not None:
                    cname = node_text(name_node, source_bytes)
                    line_start = node.start_point[0] + 1
                    line_end = node.end_point[0] + 1
                    result.symbols.append(
                        ExtractedSymbol(
                            name=cname,
                            qualified_name=cname,
                            kind="class",
                            signature=lines[node.start_point[0]].strip(),
                            docstring=None,
                            line_start=line_start,
                            line_end=line_end,
                        )
                    )
                    if "@Entity" in content:
                        fields = re.findall(
                            r"private\s+[A-Za-z0-9_<>, ]+\s+([a-zA-Z0-9_]+)\s*;",
                            node_text(node, source_bytes),
                        )
                        result.entities.append(
                            ExtractedEntity(
                                name=cname,
                                fields=tuple(fields[:30]),
                                relationships=(),
                                line_start=line_start,
                                line_end=line_end,
                            )
                        )
            elif node.type == "method_declaration":
                name_node = node.child_by_field_name("name")
                if name_node is not None:
                    mname = node_text(name_node, source_bytes)
                    line_start = node.start_point[0] + 1
                    line_end = node.end_point[0] + 1
                    calls = _extract_calls_from_node(node, source_bytes)
                    result.symbols.append(
                        ExtractedSymbol(
                            name=mname,
                            qualified_name=mname,
                            kind="method",
                            signature=lines[node.start_point[0]].strip(),
                            docstring=None,
                            line_start=line_start,
                            line_end=line_end,
                            calls=calls,
                        )
                    )
                    # Annotations in tree-sitter-java sit inside method_declaration modifiers
                    body_node = node.child_by_field_name("body")
                    if body_node is not None:
                        ann_bytes = source_bytes[node.start_byte : body_node.start_byte]
                        ann_window = ann_bytes.decode("utf-8", errors="replace")
                    else:
                        ann_window = node_text(node, source_bytes)
                    guards: list[str] = []
                    pre_auth = _SPRING_PREAUTH_RE.search(ann_window)
                    if pre_auth:
                        roles = tuple(_ROLE_ARG_RE.findall(pre_auth.group(2)))
                        guards.append(pre_auth.group(2))
                        result.permission_guards.append(
                            ExtractedPermissionGuard(
                                guard_name="@PreAuthorize",
                                target_symbol=mname,
                                roles_or_permissions=roles,
                                line_start=line_start,
                                line_end=line_end,
                            )
                        )
                    map_m = _SPRING_METHOD_MAP_RE.search(ann_window)
                    if map_m:
                        http_method = map_m.group(1).replace("Mapping", "").upper()
                        if http_method == "REQUEST":
                            http_method = "ANY"
                        sub = (map_m.group(2) or "").lstrip("/")
                        full = f"{class_prefix}/{sub}".rstrip("/") if sub else (class_prefix or "/")
                        result.routes.append(
                            ExtractedRoute(
                                method=http_method,
                                path=full,
                                handler_name=mname,
                                line_start=max(1, line_start - 3),
                                line_end=line_end,
                                guards=tuple(guards),
                            )
                        )

        result.chunks = _build_chunks_from_symbols(content, result.symbols)
        return result


class GenericFallbackExtractor:
    """Fallback extractor for languages without dedicated framework support."""

    name = "generic-fallback"

    def supports(self, *, file_path: str, language: str, content: str) -> bool:
        _ = (file_path, language, content)
        return True

    def extract(
        self,
        *,
        file_path: str,
        language: str,
        module_name: str,
        content: str,
        tree: Tree | None,
    ) -> ParsedFileResult:
        _ = tree
        return ParsedFileResult(
            file_path=file_path,
            language=language,
            framework=None,
            module_name=module_name,
            is_fallback_parsed=True,
            chunks=_fallback_line_chunks(content),
        )


_EXTRACTOR_REGISTRY: list[CodeExtractor] = [
    PythonWebExtractor(),
    TypeScriptReactExtractor(),
    SpringBootExtractor(),
    GenericFallbackExtractor(),
]


def parse_and_extract_file(
    *,
    file_path: str,
    language: str,
    module_name: str,
    content: str,
) -> ParsedFileResult:
    """Parse source code with tree-sitter and run the matching framework extractor."""
    tree = parse_ast(language, content)
    for extractor in _EXTRACTOR_REGISTRY:
        if extractor.supports(file_path=file_path, language=language, content=content):
            return extractor.extract(
                file_path=file_path,
                language=language,
                module_name=module_name,
                content=content,
                tree=tree,
            )
    return GenericFallbackExtractor().extract(
        file_path=file_path,
        language=language,
        module_name=module_name,
        content=content,
        tree=tree,
    )
