"""Repository file filtering, secret redaction, monorepo detection, and safe decoding."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.redaction import is_sensitive_file, redact_secrets
from app.ingestion.cloner import safe_resolve_child

IGNORED_DIRS = {
    ".git",
    "node_modules",
    "vendor",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".turbo",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "target",
    "out",
    "coverage",
}

IGNORED_FILENAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "pipfile.lock",
    "cargo.lock",
    "composer.lock",
    "gemfile.lock",
    ".ds_store",
    "thumbs.db",
}

BINARY_OR_ASSET_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".pdf",
    ".docx",
    ".xlsx",
    ".zip",
    ".tar",
    ".gz",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp4",
    ".mp3",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".pyc",
    ".class",
    ".jar",
    ".map",
}

_MONOREPO_MARKERS = {"package.json", "pyproject.toml", "pom.xml", "build.gradle", "go.mod"}
_LAYER_NAMES = {
    "api",
    "backend",
    "frontend",
    "server",
    "client",
    "core",
    "utils",
    "util",
    "common",
    "shared",
    "lib",
    "libs",
    "helpers",
    "helper",
    "middleware",
    "middlewares",
    "models",
    "schemas",
    "services",
    "repositories",
    "controllers",
    "routers",
    "routes",
    "handlers",
    "components",
    "views",
    "pages",
    "hooks",
    "src",
    "app",
    "apps",
    "modules",
    "integrations",
    "v1",
    "v2",
}
_DOC_OR_CONFIG_EXTENSIONS = {
    ".md",
    ".mdx",
    ".rst",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".conf",
    ".env",
    ".lock",
}
_DOC_OR_CONFIG_NAMES = {
    "dockerfile",
    "makefile",
    "license",
    "readme",
    "changelog",
    "contributing",
    ".gitignore",
    ".gitattributes",
    ".editorconfig",
}
_DOMAIN_ALIAS_MAP: dict[str, str] = {
    "sales": "Sales Orders",
    "salesorder": "Sales Orders",
    "salesorders": "Sales Orders",
    "order": "Sales Orders",
    "orders": "Sales Orders",
    "customer": "Sales Orders",
    "customers": "Sales Orders",
    "purchase": "Purchase Orders",
    "purchaseorder": "Purchase Orders",
    "purchaseorders": "Purchase Orders",
    "po": "Purchase Orders",
    "procurement": "Purchase Orders",
    "supplier": "Purchase Orders",
    "inventory": "Inventory & Warehousing",
    "stock": "Inventory & Warehousing",
    "warehouse": "Inventory & Warehousing",
    "warehouses": "Inventory & Warehousing",
    "dispatch": "Inventory & Warehousing",
    "replenishment": "Inventory & Warehousing",
    "invoicing": "Billing & Invoicing",
    "invoice": "Billing & Invoicing",
    "invoices": "Billing & Invoicing",
    "billing": "Billing & Invoicing",
    "ledger": "Billing & Invoicing",
    "payment": "Billing & Invoicing",
    "notifications": "Notifications",
    "notification": "Notifications",
    "alert": "Notifications",
    "alerts": "Notifications",
    "webhook": "Notifications",
    "auth": "Access Control",
    "guards": "Access Control",
    "guard": "Access Control",
    "permission": "Access Control",
    "permissions": "Access Control",
    "access": "Access Control",
}
_GENERIC_STEMS = {"routes", "router", "models", "model", "index", "main", "app", "service"}


def is_doc_or_config_file(relative_path: str) -> bool:
    """Return True for documentation, markdown, or configuration files."""
    p = Path(relative_path)
    name_low = p.name.lower()
    if p.suffix.lower() in _DOC_OR_CONFIG_EXTENSIONS or name_low in _DOC_OR_CONFIG_NAMES:
        return True
    return any(part.lower() in {"docs", "doc", "config", ".github"} for part in p.parts[:-1])


def _split_domain_tokens(raw: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", raw)
    cleaned = re.sub(r"[_\-./:{}]+", " ", spaced).lower()
    return [tok for tok in cleaned.split() if tok]


def canonicalize_domain_module(
    relative_path: str,
    *,
    entities: list[str] | None = None,
    route_paths: list[str] | None = None,
) -> str | None:
    """Derive a business-domain module name, skipping layers, docs, and config files."""
    if is_doc_or_config_file(relative_path):
        return None

    parts = [p for p in relative_path.split("/") if p]
    if not parts:
        return None

    candidates: list[str] = []
    # Prefer domain folder segments outside technical layers
    for seg in parts[:-1]:
        for tok in _split_domain_tokens(seg):
            if tok not in _LAYER_NAMES:
                candidates.append(tok)

    # Next inspect route resources and entity names
    for rpath in route_paths or []:
        for seg in rpath.split("/"):
            if seg and not seg.startswith("{") and not seg.startswith(":"):
                for tok in _split_domain_tokens(seg):
                    if tok not in _LAYER_NAMES and tok not in {"erp"}:
                        candidates.append(tok)

    for ent in entities or []:
        for tok in _split_domain_tokens(ent):
            if tok not in _LAYER_NAMES and tok not in {"item", "status", "context", "error"}:
                candidates.append(tok)

    # Finally consider non-generic filename stem tokens
    stem_tokens = [
        tok
        for tok in _split_domain_tokens(Path(relative_path).stem)
        if tok not in _LAYER_NAMES and tok not in {"form", "item"}
    ]
    if Path(relative_path).stem.lower() not in _GENERIC_STEMS:
        candidates.extend(stem_tokens)

    # Match multi-word and single-word domain aliases to merge duplicates cleanly
    joined = "".join(candidates[:2])
    if joined in _DOMAIN_ALIAS_MAP:
        return _DOMAIN_ALIAS_MAP[joined]
    for tok in candidates:
        if tok in _DOMAIN_ALIAS_MAP:
            return _DOMAIN_ALIAS_MAP[tok]

    non_layer = [tok for tok in candidates if tok not in _LAYER_NAMES and len(tok) > 1]
    if not non_layer:
        return None
    return non_layer[0].replace("-", " ").title()


@dataclass(frozen=True)
class FilteredSourceFile:
    relative_path: str
    module_name: str
    content: str
    content_hash: str
    line_count: int
    size_bytes: int
    redacted_secret_count: int


@dataclass(frozen=True)
class FilterSummary:
    files: list[FilteredSourceFile]
    skipped_count: int
    sub_apps: list[str]
    total_bytes: int


def infer_module_name(relative_path: str, sub_apps: list[str]) -> str:
    """Derive an initial module label from directory hierarchy or business domain."""
    if is_doc_or_config_file(relative_path):
        return "Documentation & Config"
    canonical = canonicalize_domain_module(relative_path)
    if canonical:
        parts = [p for p in relative_path.split("/") if p]
        if (
            len(parts) >= 3
            and parts[0] in {"src", "app"}
            and parts[1].lower() not in _DOMAIN_ALIAS_MAP
        ):
            return parts[1]
        for sub in sub_apps:
            if relative_path.startswith(f"{sub}/"):
                remainder = relative_path.removeprefix(f"{sub}/").split("/")
                if len(remainder) >= 2:
                    return f"{sub}/{canonical}"
        return canonical
    parts = [p for p in relative_path.split("/") if p]
    for seg in parts[:-1]:
        if seg.lower() not in _LAYER_NAMES:
            return seg
    return "Shared Application"


def detect_sub_apps(root_dir: Path) -> list[str]:
    """Detect monorepo sub-applications by locating nested build/manifest files."""
    sub_apps: list[str] = []
    for path in root_dir.rglob("*"):
        if not path.is_file():
            continue
        if any(part in IGNORED_DIRS for part in path.parts):
            continue
        if path.name.lower() in _MONOREPO_MARKERS:
            rel_parent = path.parent.relative_to(root_dir).as_posix()
            if rel_parent not in {"", "."} and rel_parent not in sub_apps:
                sub_apps.append(rel_parent)
    return sorted(sub_apps)


def filter_repository_files(root_dir: Path, settings: Settings) -> FilterSummary:
    """Walk cloned workspace, enforce size/count caps, drop noise/secrets, and decode text."""
    sub_apps = detect_sub_apps(root_dir)
    accepted: list[FilteredSourceFile] = []
    skipped_count = 0
    total_bytes = 0
    max_total_bytes = settings.max_repo_size_mb * 1024 * 1024

    for path in sorted(root_dir.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(root_dir).as_posix()
        safe_resolve_child(root_dir, rel)

        parts_lower = {p.lower() for p in path.parts}
        if parts_lower & IGNORED_DIRS:
            skipped_count += 1
            continue

        fname_lower = path.name.lower()
        if (
            fname_lower in IGNORED_FILENAMES
            or fname_lower.endswith(".min.js")
            or fname_lower.endswith(".min.css")
            or path.suffix.lower() in BINARY_OR_ASSET_EXTENSIONS
            or is_sensitive_file(rel)
        ):
            skipped_count += 1
            continue

        size = path.stat().st_size
        if size == 0 or size > settings.max_file_size_bytes:
            skipped_count += 1
            continue

        total_bytes += size
        if total_bytes > max_total_bytes:
            raise AppError(
                status_code=400,
                title="Repository Exceeds Size Cap",
                detail=(
                    "Filtered repository size exceeds the configured "
                    f"{settings.max_repo_size_mb} MB cap."
                ),
            )

        raw_bytes = path.read_bytes()
        if b"\x00" in raw_bytes[:4096]:
            # Binary file disguised without binary extension
            skipped_count += 1
            continue

        try:
            decoded = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            decoded = raw_bytes.decode("latin-1", errors="replace")

        scrubbed, secret_hits = redact_secrets(decoded)
        content_hash = hashlib.sha256(scrubbed.encode("utf-8")).hexdigest()
        line_count = len(scrubbed.splitlines()) or 1

        accepted.append(
            FilteredSourceFile(
                relative_path=rel,
                module_name=infer_module_name(rel, sub_apps),
                content=scrubbed,
                content_hash=content_hash,
                line_count=line_count,
                size_bytes=len(scrubbed.encode("utf-8")),
                redacted_secret_count=secret_hits,
            )
        )
        if len(accepted) > settings.max_repo_files:
            raise AppError(
                status_code=400,
                title="Repository Exceeds File Count Cap",
                detail=(
                    "Repository contains more than the configured "
                    f"{settings.max_repo_files} source files."
                ),
            )

    return FilterSummary(
        files=accepted,
        skipped_count=skipped_count,
        sub_apps=sub_apps,
        total_bytes=total_bytes,
    )
