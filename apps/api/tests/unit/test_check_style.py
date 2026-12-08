"""Unit tests for scripts/check_style.py rules."""

from scripts.check_style import check_text_lines, run_style_check


def test_check_text_lines_catches_dashes_emoji_banned_and_comment_noise() -> None:
    md_bad = "This sentence has an em \u2014 dash.\nAnother - spaced dash.\nA seam" + "less tool.\n"
    md_errors = check_text_lines("README.md", md_bad)
    assert len(md_errors) == 3

    code_bad = "# Step 1: do something\n// === Banner ===\nconst msg = '\U0001f680';\n"
    code_errors = check_text_lines("apps/web/src/app/page.tsx", code_bad)
    assert len(code_errors) == 3


def test_check_text_lines_allows_cli_flags_and_normal_hyphens() -> None:
    ok_md = "# User guide\n\nUse a read-only token and run `python scripts/dev.py --help`.\n"
    assert check_text_lines("docs/user-guide.md", ok_md) == []


def test_repository_passes_style_check() -> None:
    assert run_style_check() == []
