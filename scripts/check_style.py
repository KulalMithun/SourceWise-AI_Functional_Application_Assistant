"""Style and prose checker enforcing plain technical writing and comment hygiene."""

from __future__ import annotations

import pathlib
import re
import sys

ROOT_DIR = pathlib.Path(__file__).resolve().parents[1]

SCAN_SUFFIXES = {".md", ".py", ".ts", ".tsx", ".css", ".yml", ".yaml"}
SKIP_DIR_PARTS = {
    ".git",
    ".venv",
    "node_modules",
    ".next",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "fixtures",
    "test-results",
    "playwright-report",
}
SKIP_FILES = {"api-schema.d.ts", "check_style.py", "audit-notes.md"}

EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
BANNED_RE = re.compile(
    r"\b(?:seamless(?:ly)?|powerful|robust|leverage|cutting-edge|unlock|"
    r"supercharge|revolutionize|delve|comprehensive solution|"
    r"in today['’]s fast-paced world)\b",
    re.IGNORECASE,
)
COMMENT_NOISE_RE = re.compile(
    r"^\s*(?:#|//)\s*(?:---|===|Step\s+\d+\b|Now we\b|Here we\b)",
    re.IGNORECASE,
)


def check_text_lines(rel_path: str, text: str) -> list[str]:
    """Return style violation descriptions for a single file's content."""
    errors: list[str] = []
    is_md = rel_path.endswith(".md")
    is_code = rel_path.endswith((".py", ".ts", ".tsx"))
    in_fence = False

    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if is_md and stripped.startswith("```"):
            in_fence = not in_fence
            continue

        if "\u2014" in line or "\u2013" in line:
            errors.append(f"{rel_path}:{line_no}: disallowed em or en dash")

        if EMOJI_RE.search(line):
            errors.append(f"{rel_path}:{line_no}: disallowed emoji character")

        if is_md and not in_fence:
            lstripped = line.lstrip()
            is_table_or_list = lstripped.startswith(("|", "- ", "* ", ">"))
            if not is_table_or_list:
                no_inline_code = re.sub(r"`[^`]*`", "", line)
                if " - " in no_inline_code or re.search(r"\s--\s", no_inline_code):
                    errors.append(
                        f"{rel_path}:{line_no}: spaced hyphen dash in markdown prose"
                    )

        if (is_md and not in_fence) or not is_md:
            match = BANNED_RE.search(line)
            if match:
                errors.append(
                    f"{rel_path}:{line_no}: banned filler term '{match.group(0)}'"
                )

        if is_code and COMMENT_NOISE_RE.match(line):
            errors.append(f"{rel_path}:{line_no}: banner or step-narration comment")

    return errors


def iter_project_files(root: pathlib.Path) -> list[pathlib.Path]:
    """Yield repository text files subject to style checks."""
    matched: list[pathlib.Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in SCAN_SUFFIXES:
            continue
        if path.name in SKIP_FILES:
            continue
        if any(part in SKIP_DIR_PARTS for part in path.relative_to(root).parts):
            continue
        matched.append(path)
    return sorted(matched)


def run_style_check(root: pathlib.Path = ROOT_DIR) -> list[str]:
    """Scan project files and return all detected style violations."""
    violations: list[str] = []
    for path in iter_project_files(root):
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        violations.extend(check_text_lines(rel, text))
    return violations


def main() -> None:
    violations = run_style_check(ROOT_DIR)
    if violations:
        print("Style check failed:")
        for v in violations:
            print(f"  {v}")
        sys.exit(1)
    print("Style check passed across repository files.")


if __name__ == "__main__":
    main()
