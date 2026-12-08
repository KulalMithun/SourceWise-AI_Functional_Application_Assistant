"""Generate and verify the Technology and versions table in README.md from lockfiles and configs."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import tomllib

ROOT_DIR = pathlib.Path(__file__).resolve().parents[1]
README_PATH = ROOT_DIR / "README.md"
START_MARKER = "<!-- VERSIONS_TABLE_START -->"
END_MARKER = "<!-- VERSIONS_TABLE_END -->"


def _dep_spec(deps: list[str], package_name: str) -> str:
    prefix_re = re.compile(
        rf"^{re.escape(package_name)}(?:\[[^\]]+\])?\s*([<>=!~].+?)(?:;.*)?$"
    )
    for dep in deps:
        match = prefix_re.match(dep.strip())
        if match:
            return match.group(1).strip()
    return "unspecified"


def _npm_lock_version(lock_packages: dict[str, dict[str, object]], pkg: str) -> str:
    entry = lock_packages.get(f"node_modules/{pkg}") or {}
    return str(entry.get("version") or "unspecified")


def _extract_from_image(dockerfile_path: pathlib.Path, pattern: str) -> str:
    text = dockerfile_path.read_text(encoding="utf-8")
    match = re.search(pattern, text)
    return match.group(1) if match else "unspecified"


def build_version_rows(root: pathlib.Path = ROOT_DIR) -> list[tuple[str, str, str]]:
    """Read pinned component versions from pyproject.toml, package-lock.json, Dockerfiles, and Compose."""
    pyproject = tomllib.loads(
        (root / "apps" / "api" / "pyproject.toml").read_text(encoding="utf-8")
    )
    project_cfg = pyproject["project"]
    deps: list[str] = list(project_cfg["dependencies"])

    lock_data = json.loads(
        (root / "apps" / "web" / "package-lock.json").read_text(encoding="utf-8")
    )
    lock_packages: dict[str, dict[str, object]] = lock_data.get("packages", {})

    api_dockerfile = root / "apps" / "api" / "Dockerfile"
    web_dockerfile = root / "apps" / "web" / "Dockerfile"
    compose_file = root / "docker-compose.yml"
    ci_file = root / ".github" / "workflows" / "ci.yml"

    ci_text = ci_file.read_text(encoding="utf-8")
    ci_py = re.search(r'python-version:\s*"([^"]+)"', ci_text)
    ci_node = re.search(r'node-version:\s*"([^"]+)"', ci_text)

    api_base = _extract_from_image(api_dockerfile, r"(?m)^FROM\s+(\S+)")
    web_base = _extract_from_image(web_dockerfile, r"(?m)^FROM\s+(\S+)")
    pg_image = _extract_from_image(compose_file, r"image:\s*(pgvector/pgvector:\S+)")
    redis_image = _extract_from_image(compose_file, r"image:\s*(redis:\S+)")
    mailpit_image = _extract_from_image(compose_file, r"image:\s*(axllent/mailpit:\S+)")

    return [
        (
            "Python",
            f"{project_cfg['requires-python']} (CI {ci_py.group(1) if ci_py else '3.12'})",
            "apps/api/pyproject.toml, .github/workflows/ci.yml",
        ),
        (
            "Node.js",
            f"{ci_node.group(1) if ci_node else '22'}.x",
            ".github/workflows/ci.yml, apps/web/Dockerfile",
        ),
        (
            "Next.js",
            _npm_lock_version(lock_packages, "next"),
            "apps/web/package-lock.json",
        ),
        (
            "React",
            _npm_lock_version(lock_packages, "react"),
            "apps/web/package-lock.json",
        ),
        (
            "Tailwind CSS",
            _npm_lock_version(lock_packages, "tailwindcss"),
            "apps/web/package-lock.json",
        ),
        ("FastAPI", _dep_spec(deps, "fastapi"), "apps/api/pyproject.toml"),
        ("Pydantic", _dep_spec(deps, "pydantic"), "apps/api/pyproject.toml"),
        ("SQLAlchemy", _dep_spec(deps, "sqlalchemy"), "apps/api/pyproject.toml"),
        ("Alembic", _dep_spec(deps, "alembic"), "apps/api/pyproject.toml"),
        ("PostgreSQL + pgvector (DB)", pg_image, "docker-compose.yml"),
        ("pgvector (Python)", _dep_spec(deps, "pgvector"), "apps/api/pyproject.toml"),
        ("Redis (Server)", redis_image, "docker-compose.yml"),
        ("Mailpit (Dev SMTP)", mailpit_image, "docker-compose.yml"),
        ("Arq", _dep_spec(deps, "arq"), "apps/api/pyproject.toml"),
        ("tree-sitter", _dep_spec(deps, "tree-sitter"), "apps/api/pyproject.toml"),
        ("Anthropic SDK", _dep_spec(deps, "anthropic"), "apps/api/pyproject.toml"),
        ("OpenAI SDK", _dep_spec(deps, "openai"), "apps/api/pyproject.toml"),
        (
            "WeasyPrint (Linux PDF)",
            _dep_spec(deps, "weasyprint"),
            "apps/api/pyproject.toml",
        ),
        ("fpdf2 (PDF fallback)", _dep_spec(deps, "fpdf2"), "apps/api/pyproject.toml"),
        (
            "python-docx (DOCX)",
            _dep_spec(deps, "python-docx"),
            "apps/api/pyproject.toml",
        ),
        ("API Docker base image", api_base, "apps/api/Dockerfile"),
        ("Web Docker base image", web_base, "apps/web/Dockerfile"),
    ]


def render_markdown_table(root: pathlib.Path = ROOT_DIR) -> str:
    """Format component rows as a Markdown table."""
    lines = [
        "| Component | Version | Where it is pinned |",
        "| --- | --- | --- |",
    ]
    for component, version, pinned in build_version_rows(root):
        lines.append(f"| {component} | `{version}` | `{pinned}` |")
    return "\n".join(lines)


def check_or_update_readme(write: bool = False, root: pathlib.Path = ROOT_DIR) -> bool:
    """Verify or update the version table between markers in README.md."""
    readme = root / "README.md"
    content = readme.read_text(encoding="utf-8")
    if START_MARKER not in content or END_MARKER not in content:
        raise ValueError(f"Missing {START_MARKER} / {END_MARKER} markers in README.md")

    table_md = render_markdown_table(root)
    pattern = re.compile(
        rf"{re.escape(START_MARKER)}[\s\S]*?{re.escape(END_MARKER)}",
        re.MULTILINE,
    )
    expected_block = f"{START_MARKER}\n{table_md}\n{END_MARKER}"
    match = pattern.search(content)
    assert match is not None

    if match.group(0) == expected_block:
        return True
    if write:
        updated = pattern.sub(lambda _: expected_block, content, count=1)
        readme.write_text(updated, encoding="utf-8")
        return True
    return False


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Print or verify README version table."
    )
    parser.add_argument(
        "--write", action="store_true", help="Update README.md in place."
    )
    parser.add_argument(
        "--check", action="store_true", help="Exit non-zero if README.md is stale."
    )
    args = parser.parse_args()

    if args.check:
        try:
            in_sync = check_or_update_readme(write=False)
        except ValueError as exc:
            print(str(exc))
            sys.exit(1)
        if not in_sync:
            print(
                "README.md version table is out of date. Run: python scripts/print_versions.py --write"
            )
            sys.exit(1)
        print("README.md version table matches lockfiles and configuration.")
        return

    if args.write:
        check_or_update_readme(write=True)
        print("Updated README.md version table.")
        return

    print(render_markdown_table())


if __name__ == "__main__":
    main()
