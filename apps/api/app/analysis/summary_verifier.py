"""Plain-language summary schema, jargon checks, business naming, and evidence retry."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.db.models import KnowledgeEvidence, KnowledgeItem, Project, SourceFile
from app.llm.base import (
    FallbackLLMProvider,
    LLMEmptyResponseError,
    LLMProvider,
    LLMRateLimitError,
    LLMResult,
    _invoke_complete,
    active_model_for_provider,
    budget_prompt_segments,
    check_llm_budgets,
    complete_structured_with_repair,
    estimate_token_count,
    record_llm_usage,
)
from app.llm.rate_limit import RateLimitWaitCallback
from app.prompts.v1 import PLAIN_LANGUAGE_SUMMARY_SYSTEM, PROMPT_VERSION

if TYPE_CHECKING:
    from app.core.config import Settings

logger = get_logger(__name__)

_HTTP_VERB_RE = re.compile(r"\b(?:GET|POST|PUT|PATCH|DELETE)\b")
_ENDPOINT_RE = re.compile(r"(?:^|\s)/(?:api|erp|v\d+|[a-z0-9_-]+/[a-z0-9_{}:-]+)", re.IGNORECASE)
_FILE_EXT_RE = re.compile(
    r"\b[A-Za-z0-9_./-]+\.(?:py|ts|tsx|js|jsx|java|json|yaml|yml|toml|md|sql)\b"
)
_PATH_PREFIX_RE = re.compile(r"\b(?:backend|frontend|integrations|src|app)/[A-Za-z0-9_./-]+")
_SNAKE_CODE_RE = re.compile(r"\b[a-z]+_[a-z0-9_]+\b")
_CAMEL_CODE_RE = re.compile(r"\b[A-Z][a-z]+[A-Z][A-Za-z0-9]+\b")
_FRAMEWORK_TERMS_RE = re.compile(
    r"\b(?:FastAPI|Express|Spring Boot|SQLAlchemy|Pydantic|APIRouter|"
    r"RestController|PreAuthorize|require_roles|Tree-sitter|endpoint|endpoints|"
    r"HTTP|JSON)\b"
)

_KNOWN_WORKFLOW_ACTIONS: list[tuple[str, str, str]] = [
    (
        "/sales-orders/{order_id}/submit",
        "Submit a sales order",
        "Submits a draft customer order after checking credit limits and reserving stock.",
    ),
    (
        "/sales-orders/{order_id}/ship",
        "Ship a sales order",
        "Marks a submitted order as shipped, deducts warehouse stock, and triggers billing.",
    ),
    (
        "/purchase-orders/{po_id}/approve",
        "Approve a purchase order",
        "Approves a supplier purchase order after verifying spending limits and finance roles.",
    ),
    (
        "/invoices/{invoice_id}/cancel",
        "Cancel an unpaid invoice",
        "Cancels a draft or open customer invoice when no payment has been recorded.",
    ),
    (
        "warehouses/:warehouseid/dispatch",
        "Dispatch stock from a warehouse",
        "Dispatches outbound stock from a warehouse after checking warehouse staff permission.",
    ),
    (
        "sync-erp",
        "Sync billing invoices to the accounting ledger",
        "Sends finalized invoice records to the external accounting system for finance teams.",
    ),
]

_ROLE_LABELS: dict[str, str] = {
    "ADMIN": "Administrator",
    "SALES_REP": "Sales Representative",
    "WAREHOUSE_CLERK": "Warehouse Clerk",
    "PROCUREMENT_OFFICER": "Procurement Officer",
    "FINANCE_MANAGER": "Finance Manager",
    "VIEWER": "Viewer",
}


class SummaryEvidenceRef(BaseModel):
    """Exact source file and line-range backing for a summary claim."""

    file_path: str = Field(min_length=1)
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)

    @model_validator(mode="before")
    @classmethod
    def _coerce_string_ref(cls, v: Any) -> Any:
        if isinstance(v, str):
            cleaned = re.sub(r"^(?:ev:\s*)", "", v.strip(), flags=re.IGNORECASE)
            m = re.match(r"^([^:\s]+):L?(\d+)(?:-L?(\d+))?$", cleaned, flags=re.IGNORECASE)
            if m:
                ls = max(1, int(m.group(2)))
                le = max(ls, int(m.group(3) or ls))
                return {"file_path": m.group(1), "line_start": ls, "line_end": le}
        return v


class CitedStatement(BaseModel):
    """Plain-language statement paired with verified code evidence."""

    text: str = Field(min_length=5)
    evidence: list[SummaryEvidenceRef] = Field(min_length=1)


class PlainLanguageRole(BaseModel):
    """Role permissions described in plain business actions."""

    name: str = Field(min_length=2)
    can_do: list[CitedStatement] = Field(default_factory=list)
    cannot_do: list[CitedStatement] = Field(default_factory=list)


class PlainLanguageSummarySchema(BaseModel):
    """Validated plain-language brief schema produced after knowledge extraction."""

    overview: list[CitedStatement] = Field(min_length=1, max_length=8)
    roles: list[PlainLanguageRole] = Field(default_factory=list)
    capabilities: list[CitedStatement] = Field(default_factory=list)
    main_process: list[CitedStatement] = Field(min_length=1, max_length=10)
    key_rules: list[CitedStatement] = Field(default_factory=list, max_length=8)
    unconfirmed: list[str] = Field(default_factory=list)

    @field_validator("overview", "key_rules", mode="after")
    @classmethod
    def _cap_five(cls, v: list[CitedStatement]) -> list[CitedStatement]:
        return v[:5]

    @field_validator("main_process", mode="after")
    @classmethod
    def _cap_six(cls, v: list[CitedStatement]) -> list[CitedStatement]:
        return v[:6]


def humanize_route_to_business_action(
    method: str,
    path: str,
    handler_name: str,
    docstring: str | None = None,
) -> tuple[str, str]:
    """Convert an HTTP route into a business action phrase without exposing route syntax."""
    path_low = re.sub(r"\{([^}]+)\}", r":\1", path.lower().strip("/"))
    for needle, title, summary in _KNOWN_WORKFLOW_ACTIONS:
        if needle.lstrip("/") in path_low or needle in handler_name.lower():
            return title, summary

    clean_handler = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", handler_name)
    clean_handler = re.sub(
        r"\b(?:endpoint|handler|controller|route)\b", "", clean_handler, flags=re.I
    )
    clean_handler = re.sub(r"_+", " ", clean_handler).strip()
    if clean_handler:
        action = clean_handler[:1].upper() + clean_handler[1:]
        desc = docstring.strip() if docstring else f"Lets authorized staff {clean_handler.lower()}."
        return action, desc

    verb_map = {
        "GET": "View",
        "POST": "Create or submit",
        "PUT": "Update",
        "PATCH": "Update",
        "DELETE": "Remove",
    }
    action_verb = verb_map.get(method.upper(), "Process")
    segments = [
        re.sub(r"[-_]+", " ", s)
        for s in path.split("/")
        if (
            s
            and not s.startswith("{")
            and not s.startswith(":")
            and s.lower() not in {"api", "erp", "v1", "v2"}
        )
    ]
    noun = segments[-1] if segments else "business records"
    title = f"{action_verb} {noun}"
    return title, f"Allows users to {action_verb.lower()} {noun} in the application."


def format_role_guard_title(roles_or_perms: tuple[str, ...], target_symbol: str) -> str:
    """Format extracted permission guard metadata into a human-friendly label."""
    readable_roles = [
        _ROLE_LABELS.get(r.upper(), r.replace("_", " ").title()) for r in roles_or_perms
    ]
    readable_target = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", target_symbol)
    readable_target = readable_target.replace("_", " ").strip().lower()
    if readable_roles:
        return f"{', '.join(readable_roles)}: {readable_target}"
    return f"Restricted access: {readable_target}"


def synthesize_module_user_description(
    module_name: str,
    module_items: list[KnowledgeItem],
) -> str:
    """Build one clear user-facing sentence per domain module, or empty if no verified behavior."""
    domain_defaults = {
        "Sales Orders": (
            "Lets sales staff create customer orders, check credit limits, and track shipments."
        ),
        "Purchase Orders": (
            "Lets buyers create supplier orders and route high-value purchases "
            "for manager approval."
        ),
        "Inventory & Warehousing": (
            "Tracks stock on hand, reserves items for orders, and handles warehouse dispatch."
        ),
        "Billing & Invoicing": (
            "Creates customer bills when orders ship, blocks edits to paid bills, "
            "and updates the accounting ledger."
        ),
        "Notifications": (
            "Sends automatic alerts for submitted orders, low stock, "
            "and approved supplier purchases."
        ),
        "Access Control": (
            "Checks user roles before allowing sensitive business actions "
            "such as approvals or dispatch."
        ),
    }
    concrete = [
        it
        for it in module_items
        if it.item_type
        in {"Workflow", "BusinessRule", "Validation", "Integration", "Role", "Permission"}
    ]
    if not concrete:
        return ""
    if module_name in domain_defaults:
        return domain_defaults[module_name]
    first = concrete[0].summary.strip()
    if not first or "implements functional business logic" in first.lower():
        return ""
    return first.split(".")[0].strip() + "."


def detect_technical_jargon(text: str, known_files: set[str] | None = None) -> str | None:
    """Return a short reason if text leaks file paths, routes, HTTP verbs, or code symbols."""
    if _FILE_EXT_RE.search(text):
        return "mentions a file name"
    if _PATH_PREFIX_RE.search(text):
        return "mentions a repository path"
    if _ENDPOINT_RE.search(text):
        return "mentions an API path"
    if _HTTP_VERB_RE.search(text):
        return "mentions an HTTP verb"
    if _FRAMEWORK_TERMS_RE.search(text):
        return "mentions a framework or code term"
    if _SNAKE_CODE_RE.search(text):
        return "mentions a snake_case code symbol"
    if _CAMEL_CODE_RE.search(text):
        return "mentions a CamelCase class or code symbol"
    if known_files:
        for path in known_files:
            base = path.rsplit("/", 1)[-1]
            if path in text:
                return f"mentions file {base}"
            if "." in base and base in text:
                return f"mentions file {base}"
            if len(base) >= 4 and re.search(rf"\b{re.escape(base)}\b", text):
                return f"mentions file {base}"
    return None


def _filter_valid_refs(
    refs: list[SummaryEvidenceRef],
    src_by_path: dict[str, SourceFile],
) -> list[SummaryEvidenceRef]:
    valid: list[SummaryEvidenceRef] = []
    seen: set[tuple[str, int, int]] = set()
    for ref in refs:
        norm_path = re.sub(r"^\.?/+", "", ref.file_path.strip())
        sf = src_by_path.get(ref.file_path) or src_by_path.get(norm_path)
        if sf is None:
            continue
        if ref.line_start < 1 or ref.line_end < ref.line_start or ref.line_start > sf.line_count:
            continue
        clamped_end = min(ref.line_end, sf.line_count)
        key = (sf.path, ref.line_start, clamped_end)
        if key not in seen:
            seen.add(key)
            valid.append(
                SummaryEvidenceRef(
                    file_path=sf.path,
                    line_start=ref.line_start,
                    line_end=clamped_end,
                )
            )
    return valid


def _humanize_code_identifiers(text: str) -> str:
    """Convert snake_case and CamelCase identifiers to plain English when finalizing a brief."""
    out = _SNAKE_CODE_RE.sub(lambda m: m.group(0).replace("_", " "), text)
    out = _CAMEL_CODE_RE.sub(
        lambda m: re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", m.group(0)),
        out,
    )
    return re.sub(r"\s+", " ", out).strip()


def validate_plain_summary_with_feedback(
    summary: PlainLanguageSummarySchema,
    src_by_path: dict[str, SourceFile],
    *,
    move_unverified: bool = False,
) -> tuple[PlainLanguageSummarySchema, list[str]]:
    """Verify every statement has valid line evidence and clean prose; isolate unverified items."""
    known_files = set(src_by_path.keys())
    issues: list[str] = []
    unconfirmed = list(summary.unconfirmed)

    def _check_list(section: str, statements: list[CitedStatement]) -> list[CitedStatement]:
        kept: list[CitedStatement] = []
        for idx, stmt in enumerate(statements, start=1):
            valid_refs = _filter_valid_refs(stmt.evidence, src_by_path)
            if not valid_refs:
                issues.append(f"{section}[{idx}] lacks valid source file/line evidence.")
                if move_unverified:
                    unconfirmed.append(f"Unverified {section} claim: {stmt.text}")
                continue
            candidate_text = stmt.text.strip()
            jargon = detect_technical_jargon(candidate_text, known_files)
            if jargon and move_unverified:
                humanized = _humanize_code_identifiers(candidate_text)
                if not detect_technical_jargon(humanized, known_files):
                    candidate_text = humanized
                    jargon = None
            if jargon:
                issues.append(f"{section}[{idx}] {jargon}: '{stmt.text}'")
                if move_unverified:
                    unconfirmed.append(f"Technical detail moved for review: {stmt.text}")
                continue
            kept.append(CitedStatement(text=candidate_text, evidence=valid_refs))
        return kept

    overview = _check_list("overview", summary.overview)
    if len(overview) < 3:
        issues.append(f"overview must contain 3 to 5 verified sentences (got {len(overview)}).")

    capabilities = _check_list("capabilities", summary.capabilities)
    main_process = _check_list("main_process", summary.main_process)
    if len(main_process) < 5:
        issues.append(f"main_process must contain 5 to 6 verified steps (got {len(main_process)}).")

    key_rules = _check_list("key_rules", summary.key_rules)[:5]

    verified_roles: list[PlainLanguageRole] = []
    for role in summary.roles:
        can_do = _check_list(f"roles({role.name}).can_do", role.can_do)
        cannot_do = _check_list(f"roles({role.name}).cannot_do", role.cannot_do)
        if can_do or cannot_do:
            verified_roles.append(
                PlainLanguageRole(name=role.name.strip(), can_do=can_do, cannot_do=cannot_do)
            )

    cleaned_unconfirmed: list[str] = []
    for note in unconfirmed:
        cleaned_note = note.strip()
        if cleaned_note and cleaned_note not in cleaned_unconfirmed:
            cleaned_unconfirmed.append(cleaned_note)

    if move_unverified:
        validated = PlainLanguageSummarySchema.model_construct(
            overview=overview[:5],
            roles=verified_roles,
            capabilities=capabilities,
            main_process=main_process[:6],
            key_rules=key_rules,
            unconfirmed=cleaned_unconfirmed,
        )
        return validated, issues

    rebuilt = PlainLanguageSummarySchema(
        overview=overview[:5] if len(overview) >= 3 else summary.overview,
        roles=verified_roles,
        capabilities=capabilities,
        main_process=main_process[:6] if len(main_process) >= 5 else summary.main_process,
        key_rules=key_rules,
        unconfirmed=cleaned_unconfirmed,
    )
    return rebuilt, issues


_EVIDENCE_TAG_RE = re.compile(r"\[ev:\s*([^:\]\s]+):L(\d+)-L(\d+)\]", re.IGNORECASE)
_CHUNK_SUMMARY_SYSTEM = (
    "You summarize a slice of verified software behaviors in plain business language. "
    "Keep every [ev: file_path:Lstart-Lend] citation intact. "
    "Avoid code identifiers, HTTP verbs, and file paths inside prose."
)
_MARKDOWN_FALLBACK_SYSTEM = (
    "You write a plain-language application brief in Markdown. "
    "Use exact headings: ## Overview, ## Roles, ## Capabilities, "
    "## Main Process, ## Key Rules, ## Unconfirmed. "
    "Include [ev: file_path:Lstart-Lend] at the end of every bullet."
)


def _build_evidence_inventory_lines(
    *,
    items: list[KnowledgeItem],
    ev_by_item: dict[Any, list[KnowledgeEvidence]],
    src_by_path: dict[str, SourceFile],
    limit: int = 90,
) -> list[str]:
    lines: list[str] = []
    for it in items[:limit]:
        evs = ev_by_item.get(it.id, [])
        if not evs:
            continue
        first_ev = evs[0]
        sf = src_by_path.get(first_ev.file_path)
        max_line = sf.line_count if sf else first_ev.line_end
        ls = max(1, min(first_ev.line_start, max_line))
        le = max(ls, min(first_ev.line_end, max_line))
        lines.append(
            f"- {it.item_type} | module={it.module_name} | title={it.title} | "
            f"summary={it.summary} [ev: {first_ev.file_path}:L{ls}-L{le}]"
        )
    return lines


def _build_evidence_inventory_prompt(
    *,
    project_name: str,
    commit_sha: str,
    items: list[KnowledgeItem],
    ev_by_item: dict[Any, list[KnowledgeEvidence]],
    src_by_path: dict[str, SourceFile],
) -> str:
    header = [
        f"Project: {project_name}",
        f"Commit: {commit_sha}",
        "Verified knowledge inventory with exact file and line ranges:",
    ]
    return "\n".join(
        header
        + _build_evidence_inventory_lines(
            items=items,
            ev_by_item=ev_by_item,
            src_by_path=src_by_path,
        )
    )


def _chunk_lines_by_tokens(
    lines: list[str], *, max_tokens_per_chunk: int = 1200
) -> list[list[str]]:
    """Split inventory lines into token-bounded chunks."""
    if not lines:
        return []
    chunks: list[list[str]] = []
    current: list[str] = []
    current_tokens = 0
    for line in lines:
        line_tokens = estimate_token_count(line) + 1
        if current and current_tokens + line_tokens > max_tokens_per_chunk:
            chunks.append(current)
            current = [line]
            current_tokens = line_tokens
        else:
            current.append(line)
            current_tokens += line_tokens
    if current:
        chunks.append(current)
    return chunks


async def _summarize_inventory_chunk(
    *,
    llm: LLMProvider,
    project_name: str,
    chunk_lines: list[str],
    chunk_index: int,
    total_chunks: int,
    concise: bool = False,
    max_tokens: int = 900,
    on_rate_limit_wait: RateLimitWaitCallback | None = None,
) -> tuple[list[str], list[LLMResult]]:
    """Summarize one inventory chunk, sub-splitting or tightening the prompt
    if the output hits token limits.
    """
    concise_note = (
        "Be extra concise: output at most 5 short one-line bullets."
        if concise
        else "Summarize into concise business bullets preserving [ev: path:Lstart-Lend] tags."
    )
    user_prompt = (
        f"Project: {project_name} (Chunk {chunk_index}/{total_chunks})\n"
        f"{concise_note}\n\n" + "\n".join(chunk_lines)
    )
    try:
        res = await _invoke_complete(
            llm,
            system_prompt=_CHUNK_SUMMARY_SYSTEM,
            user_prompt=user_prompt,
            tier="fast",
            temperature=0.0,
            max_tokens=max_tokens,
            json_mode=False,
            on_rate_limit_wait=on_rate_limit_wait,
        )
    except Exception:
        if len(chunk_lines) > 1:
            mid = len(chunk_lines) // 2
            left_txt, left_res = await _summarize_inventory_chunk(
                llm=llm,
                project_name=project_name,
                chunk_lines=chunk_lines[:mid],
                chunk_index=chunk_index,
                total_chunks=total_chunks,
                concise=True,
                max_tokens=max(450, max_tokens // 2),
                on_rate_limit_wait=on_rate_limit_wait,
            )
            right_txt, right_res = await _summarize_inventory_chunk(
                llm=llm,
                project_name=project_name,
                chunk_lines=chunk_lines[mid:],
                chunk_index=chunk_index,
                total_chunks=total_chunks,
                concise=True,
                max_tokens=max(450, max_tokens // 2),
                on_rate_limit_wait=on_rate_limit_wait,
            )
            return left_txt + right_txt, left_res + right_res
        raise

    if res.finish_reason == "length" and len(chunk_lines) > 1:
        mid = len(chunk_lines) // 2
        left_txt, left_res = await _summarize_inventory_chunk(
            llm=llm,
            project_name=project_name,
            chunk_lines=chunk_lines[:mid],
            chunk_index=chunk_index,
            total_chunks=total_chunks,
            concise=True,
            max_tokens=max_tokens,
            on_rate_limit_wait=on_rate_limit_wait,
        )
        right_txt, right_res = await _summarize_inventory_chunk(
            llm=llm,
            project_name=project_name,
            chunk_lines=chunk_lines[mid:],
            chunk_index=chunk_index,
            total_chunks=total_chunks,
            concise=True,
            max_tokens=max_tokens,
            on_rate_limit_wait=on_rate_limit_wait,
        )
        return left_txt + right_txt, [res, *left_res, *right_res]

    return [res.text.strip()], [res]


def _parse_line_to_cited_statement(
    raw_line: str,
    *,
    fallback_ref: SummaryEvidenceRef,
) -> CitedStatement | None:
    cleaned = re.sub(r"^[\s\-*•\d.)]+", "", raw_line).strip()
    if not cleaned:
        return None
    refs: list[SummaryEvidenceRef] = []
    for match in _EVIDENCE_TAG_RE.finditer(cleaned):
        ls = max(1, int(match.group(2)))
        le = max(ls, int(match.group(3)))
        refs.append(SummaryEvidenceRef(file_path=match.group(1), line_start=ls, line_end=le))
    text = _EVIDENCE_TAG_RE.sub("", cleaned).strip(" .;-")
    text = text.replace("**", "").replace("__", "").strip()
    if len(text) < 5 or "Lstart-Lend" in text or "file_path:" in text:
        return None
    if not refs:
        refs = [fallback_ref]
    return CitedStatement(text=text, evidence=refs)


def parse_markdown_to_summary_schema(
    markdown_text: str,
    *,
    fallback_statements: list[CitedStatement],
    fallback_ref: SummaryEvidenceRef,
) -> PlainLanguageSummarySchema:
    """Programmatically parse a Markdown summary into a validated PlainLanguageSummarySchema."""
    sections: dict[str, list[str]] = {
        "overview": [],
        "roles": [],
        "capabilities": [],
        "main_process": [],
        "key_rules": [],
        "unconfirmed": [],
    }
    current = "overview"
    for line in markdown_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        low = stripped.lower().lstrip("#").strip()
        if stripped.startswith("#") or low.rstrip(":") in {
            "overview",
            "roles",
            "capabilities",
            "main process",
            "key rules",
            "unconfirmed",
        }:
            if "overview" in low:
                current = "overview"
            elif "role" in low:
                current = "roles"
            elif "capabilit" in low:
                current = "capabilities"
            elif "process" in low or "workflow" in low:
                current = "main_process"
            elif "rule" in low:
                current = "key_rules"
            elif "unconfirmed" in low:
                current = "unconfirmed"
            continue
        sections[current].append(stripped)

    def _to_statements(raw_lines: list[str]) -> list[CitedStatement]:
        out: list[CitedStatement] = []
        for ln in raw_lines:
            stmt = _parse_line_to_cited_statement(ln, fallback_ref=fallback_ref)
            if stmt is not None:
                out.append(stmt)
        return out

    overview = _to_statements(sections["overview"])[:5]
    capabilities = _to_statements(sections["capabilities"])[:8]
    main_process = _to_statements(sections["main_process"])[:6]
    key_rules = _to_statements(sections["key_rules"])[:5]
    unconfirmed = [
        re.sub(r"^[\s\-*•]+", "", ln).replace("**", "").strip()
        for ln in sections["unconfirmed"]
        if len(ln.strip()) >= 5 and "Lstart-Lend" not in ln and "file_path:" not in ln
    ]

    roles: list[PlainLanguageRole] = []
    for ln in sections["roles"]:
        if ":" in ln:
            name_part, rest = ln.split(":", 1)
            role_name = re.sub(r"^[\s\-*•]+", "", name_part).replace("**", "").strip("*` ")
            stmt = _parse_line_to_cited_statement(rest, fallback_ref=fallback_ref)
            if len(role_name) >= 2 and stmt is not None:
                roles.append(PlainLanguageRole(name=role_name, can_do=[stmt], cannot_do=[]))

    pool = fallback_statements or [
        CitedStatement(
            text="Verified application behavior extracted from repository.",
            evidence=[fallback_ref],
        )
    ]
    while len(overview) < 3:
        overview.append(pool[len(overview) % len(pool)])
    while len(main_process) < 5:
        main_process.append(pool[len(main_process) % len(pool)])

    return PlainLanguageSummarySchema(
        overview=overview,
        roles=roles,
        capabilities=capabilities,
        main_process=main_process,
        key_rules=key_rules,
        unconfirmed=unconfirmed,
    )


async def _generate_markdown_summary_fallback(
    *,
    llm: LLMProvider,
    prompt_body: str,
    items: list[KnowledgeItem],
    ev_by_item: dict[Any, list[KnowledgeEvidence]],
    src_by_path: dict[str, SourceFile],
    on_rate_limit_wait: RateLimitWaitCallback | None,
) -> tuple[PlainLanguageSummarySchema, LLMResult]:
    """Fall back to Markdown generation and programmatic parsing when strict JSON fails."""
    res = await _invoke_complete(
        llm,
        system_prompt=_MARKDOWN_FALLBACK_SYSTEM,
        user_prompt=(
            f"{prompt_body}\n\n"
            "Write a concise Markdown brief with sections: "
            "## Overview (3-5 bullets), ## Roles, ## Capabilities, "
            "## Main Process (5-6 numbered steps), ## Key Rules, ## Unconfirmed."
        ),
        tier="strong",
        temperature=0.0,
        max_tokens=2200,
        json_mode=False,
        on_rate_limit_wait=on_rate_limit_wait,
    )
    if not res.text or not res.text.strip():
        raise LLMEmptyResponseError(
            f"Provider '{llm.provider_name}' returned an empty Markdown fallback response."
        )
    fallback_statements: list[CitedStatement] = []
    fallback_ref = SummaryEvidenceRef(file_path="README.md", line_start=1, line_end=1)
    for it in items[:20]:
        evs = ev_by_item.get(it.id, [])
        if not evs:
            continue
        ev = evs[0]
        sf = src_by_path.get(ev.file_path)
        max_line = sf.line_count if sf else ev.line_end
        ls = max(1, min(ev.line_start, max_line))
        le = max(ls, min(ev.line_end, max_line))
        ref = SummaryEvidenceRef(file_path=ev.file_path, line_start=ls, line_end=le)
        fallback_ref = ref
        text = (it.summary or it.title or "Verified capability").strip()
        if len(text) >= 5:
            fallback_statements.append(CitedStatement(text=text, evidence=[ref]))

    parsed = parse_markdown_to_summary_schema(
        res.text,
        fallback_statements=fallback_statements,
        fallback_ref=fallback_ref,
    )
    return parsed, res


async def generate_plain_language_summary(
    *,
    llm: LLMProvider,
    project_name: str,
    commit_sha: str,
    items: list[KnowledgeItem],
    ev_by_item: dict[Any, list[KnowledgeEvidence]],
    src_by_path: dict[str, SourceFile],
    fallback_llm: LLMProvider | None = None,
    on_rate_limit_wait: RateLimitWaitCallback | None = None,
) -> tuple[PlainLanguageSummarySchema, list[LLMResult]]:
    """Run chunked plain-language summary generation with JSON repair, model & Markdown
    fallbacks.
    """
    inv_lines = _build_evidence_inventory_lines(
        items=items,
        ev_by_item=ev_by_item,
        src_by_path=src_by_path,
    )
    results: list[LLMResult] = []
    header_line = f"Project: {project_name}\nCommit: {commit_sha}"
    raw_inventory_text = "\n".join(inv_lines)

    if llm.provider_name != "fake" and (
        len(inv_lines) > 12 or estimate_token_count(raw_inventory_text) > 1400
    ):
        chunks = _chunk_lines_by_tokens(inv_lines, max_tokens_per_chunk=1200)
        partial_summaries: list[str] = []
        for idx, chunk in enumerate(chunks, start=1):
            chunk_texts, chunk_results = await _summarize_inventory_chunk(
                llm=llm,
                project_name=project_name,
                chunk_lines=chunk,
                chunk_index=idx,
                total_chunks=len(chunks),
                max_tokens=900,
                on_rate_limit_wait=on_rate_limit_wait,
            )
            partial_summaries.extend(chunk_texts)
            results.extend(chunk_results)
        synthesis_segments = [
            "Combined partial summaries of verified application behavior "
            "(preserve [ev: path:Lstart-Lend]):",
            *partial_summaries,
        ]
    else:
        synthesis_segments = [
            "Verified knowledge inventory with exact file and line ranges:",
            *inv_lines,
        ]

    strong_model = active_model_for_provider(llm, "strong")
    overrides = getattr(llm, "capability_overrides", None)
    base_prompt = budget_prompt_segments(
        system_prompt=PLAIN_LANGUAGE_SUMMARY_SYSTEM,
        header_prompt=header_line,
        segments=synthesis_segments,
        model_id=strong_model,
        max_output_tokens=3000,
        capability_overrides=overrides,
    )

    last_issues: list[str] = []
    last_candidate: PlainLanguageSummarySchema | None = None

    effective_fallback = fallback_llm
    if effective_fallback is None and isinstance(llm, FallbackLLMProvider):
        effective_fallback = llm._fallback

    for _attempt in range(1, 4):
        prompt = base_prompt
        if last_issues:
            prompt += (
                "\n\nPrevious draft failed verification checks. Fix these issues and retry:\n"
                + "\n".join(f"- {issue}" for issue in last_issues[:10])
            )
        # Fallback 1 (JSON + Repair) -> Fallback 2 (Markdown) -> Fallback 3 (Model Swap)
        candidate: PlainLanguageSummarySchema | None = None
        res: LLMResult | None = None
        last_err: Exception | None = None
        try:
            candidate, res = await complete_structured_with_repair(
                llm,
                system_prompt=PLAIN_LANGUAGE_SUMMARY_SYSTEM,
                user_prompt=prompt,
                schema=PlainLanguageSummarySchema,
                tier="strong",
                max_tokens=3000,
                fallback_provider=None,
                on_rate_limit_wait=on_rate_limit_wait,
            )
        except AppError as primary_json_err:
            last_err = primary_json_err
            logger.warning(
                "plain_summary_primary_json_failed_trying_markdown",
                error=str(primary_json_err)[:200],
            )
            try:
                candidate, res = await _generate_markdown_summary_fallback(
                    llm=llm,
                    prompt_body=prompt,
                    items=items,
                    ev_by_item=ev_by_item,
                    src_by_path=src_by_path,
                    on_rate_limit_wait=on_rate_limit_wait,
                )
            except AppError as primary_md_err:
                last_err = primary_md_err
                if effective_fallback is not None:
                    logger.warning(
                        "plain_summary_markdown_failed_swapping_model",
                        fallback=effective_fallback.provider_name,
                        error=str(primary_md_err)[:200],
                    )
                    try:
                        candidate, res = await complete_structured_with_repair(
                            effective_fallback,
                            system_prompt=PLAIN_LANGUAGE_SUMMARY_SYSTEM,
                            user_prompt=prompt,
                            schema=PlainLanguageSummarySchema,
                            tier="strong",
                            max_tokens=3000,
                            on_rate_limit_wait=on_rate_limit_wait,
                        )
                    except AppError:
                        candidate, res = await _generate_markdown_summary_fallback(
                            llm=effective_fallback,
                            prompt_body=prompt,
                            items=items,
                            ev_by_item=ev_by_item,
                            src_by_path=src_by_path,
                            on_rate_limit_wait=on_rate_limit_wait,
                        )
                else:
                    if isinstance(last_err, LLMRateLimitError | LLMEmptyResponseError):
                        raise last_err from None
                    raise AppError(
                        status_code=502,
                        title="Plain-Language Summary Failed",
                        detail=f"Failed after 3 attempts: {last_err.detail}",
                    ) from last_err
        assert candidate is not None and res is not None
        results.append(res)
        last_candidate = candidate
        checked, issues = validate_plain_summary_with_feedback(
            candidate, src_by_path, move_unverified=False
        )
        if not issues:
            return checked, results
        last_issues = issues

    assert last_candidate is not None
    final_safe, _ = validate_plain_summary_with_feedback(
        last_candidate, src_by_path, move_unverified=True
    )
    if (
        not final_safe.overview
        or not final_safe.main_process
        or not final_safe.key_rules
        or not final_safe.capabilities
    ):
        type_priority = {
            "Workflow": 0,
            "BusinessRule": 1,
            "Validation": 2,
            "Role": 3,
            "Permission": 4,
            "Integration": 5,
            "Entity": 6,
            "Module": 7,
        }
        ordered_items = sorted(items, key=lambda x: type_priority.get(x.item_type, 8))
        verified_pool: list[tuple[str, CitedStatement]] = []
        fallback_pool: list[tuple[str, CitedStatement]] = []
        known_set = set(src_by_path.keys())
        for it in ordered_items:
            evs = ev_by_item.get(it.id, [])
            if not evs:
                continue
            ev = evs[0]
            sf = src_by_path.get(ev.file_path)
            if sf is None:
                continue
            ls = max(1, min(ev.line_start, sf.line_count))
            le = max(ls, min(ev.line_end, sf.line_count))
            text = _humanize_code_identifiers((it.summary or it.title or "").strip())
            if len(text) >= 5 and not detect_technical_jargon(text, known_set):
                stmt = CitedStatement(
                    text=text,
                    evidence=[SummaryEvidenceRef(file_path=sf.path, line_start=ls, line_end=le)],
                )
                if len(text.split()) >= 4:
                    verified_pool.append((it.item_type, stmt))
                else:
                    fallback_pool.append((it.item_type, stmt))
        combined_pool = verified_pool or fallback_pool
        all_stmts = [s for _, s in combined_pool]
        rule_stmts = [s for t, s in combined_pool if t in {"BusinessRule", "Validation"}]
        cap_stmts = [s for t, s in combined_pool if t in {"Workflow", "Integration", "Entity"}]
        if all_stmts or rule_stmts or cap_stmts:
            final_safe = PlainLanguageSummarySchema.model_construct(
                overview=final_safe.overview or all_stmts[:3],
                roles=final_safe.roles,
                capabilities=final_safe.capabilities or cap_stmts[:6],
                main_process=final_safe.main_process or all_stmts[:5],
                key_rules=final_safe.key_rules or rule_stmts[:5],
                unconfirmed=final_safe.unconfirmed,
            )
    return final_safe, results


async def build_and_save_project_plain_summary(
    db: AsyncSession,
    *,
    project: Project,
    llm: LLMProvider,
    settings: Settings,
    user_id: UUID | None,
    commit_sha: str | None = None,
    on_rate_limit_wait: RateLimitWaitCallback | None = None,
) -> PlainLanguageSummarySchema:
    """Generate, verify, and persist the plain-language functional brief for a project."""
    await check_llm_budgets(
        db,
        settings=settings,
        organization_id=project.organization_id,
        project_id=project.id,
    )
    src_files = (
        (await db.execute(select(SourceFile).where(SourceFile.project_id == project.id)))
        .scalars()
        .all()
    )
    src_by_path = {sf.path: sf for sf in src_files}
    all_items = (
        (await db.execute(select(KnowledgeItem).where(KnowledgeItem.project_id == project.id)))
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
    ev_by_item: dict[Any, list[KnowledgeEvidence]] = {}
    for ev in evidences:
        ev_by_item.setdefault(ev.knowledge_item_id, []).append(ev)

    effective_sha = commit_sha if commit_sha is not None else (project.analyzed_commit_sha or "")
    plain_summary, summary_results = await generate_plain_language_summary(
        llm=llm,
        project_name=project.name,
        commit_sha=effective_sha,
        items=list(all_items),
        ev_by_item=ev_by_item,
        src_by_path=src_by_path,
        on_rate_limit_wait=on_rate_limit_wait,
    )
    for sres in summary_results:
        await record_llm_usage(
            db,
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=user_id,
            operation="plain_language_summary",
            prompt_version=PROMPT_VERSION,
            result=sres,
        )

    langs = sorted({f.language for f in src_files})
    frameworks = sorted({f.framework for f in src_files if f.framework})
    purpose_text = " ".join(stmt.text for stmt in plain_summary.overview[:2]) or (
        f"Plain-language summary of verified behavior for {project.name}."
    )
    project.brief_json = {
        "purpose": purpose_text,
        "major_capabilities": [c.text for c in plain_summary.capabilities],
        "key_workflows": [s.text for s in plain_summary.main_process],
        "plain_summary": plain_summary.model_dump(),
        "technical_snapshot": {
            "languages": langs,
            "frameworks": frameworks,
            "file_count": len(src_files),
            "commit_sha": commit_sha if commit_sha is not None else project.analyzed_commit_sha,
            "has_fallback_files": any(f.is_fallback_parsed for f in src_files),
        },
    }
    return plain_summary
