"""Mandatory programmatic citation verifier ensuring every claim maps to real code at commit SHA."""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Project, SourceFile
from app.services.git_provider import build_source_permalink

_WS_RE = re.compile(r"\s+")
_LINE_PREFIX_RE = re.compile(r"(?m)^\s*\d+:\s?")
_PATH_PREFIX_RE = re.compile(r"^\.?/+")


@dataclass(frozen=True)
class CandidateCitation:
    file_path: str
    symbol_name: str | None
    line_start: int
    line_end: int
    quoted_snippet: str


@dataclass(frozen=True)
class VerifiedCitation:
    file_path: str
    symbol_name: str | None
    line_start: int
    line_end: int
    quoted_snippet: str
    verified: bool
    verification_note: str
    permalink_url: str | None


@dataclass(frozen=True)
class VerificationReport:
    citations: list[VerifiedCitation]
    valid_count: int
    rejected_count: int
    adjusted_confidence: str
    force_not_enough_evidence: bool


def _normalize_ws(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def _find_snippet_line_range(lines: list[str], needle: str) -> tuple[int, int] | None:
    """Locate a normalized verbatim snippet anywhere in lines, returning 1-based (start, end)."""
    if len(needle) < 12 or not lines:
        return None
    full_norm = _normalize_ws("\n".join(lines))
    if needle not in full_norm:
        return None
    for idx in range(len(lines)):
        # Match single line or multi-line span up to 15 lines
        acc: list[str] = []
        for end_idx in range(idx, min(len(lines), idx + 15)):
            acc.append(lines[end_idx])
            if needle in _normalize_ws("\n".join(acc)):
                start_idx = idx
                while start_idx < end_idx and needle in _normalize_ws(
                    "\n".join(lines[start_idx + 1 : end_idx + 1])
                ):
                    start_idx += 1
                return start_idx + 1, end_idx + 1
    return None


async def verify_citations(
    db: AsyncSession,
    *,
    project: Project,
    candidates: list[CandidateCitation],
    claimed_confidence: str,
    allow_empty_without_rejection: bool = False,
) -> VerificationReport:
    """Confirm cited files exist at analyzed SHA, line bounds hold, and snippets match."""
    if not candidates:
        return VerificationReport(
            citations=[],
            valid_count=0,
            rejected_count=0,
            adjusted_confidence="low",
            force_not_enough_evidence=not allow_empty_without_rejection,
        )

    files = (
        (await db.execute(select(SourceFile).where(SourceFile.project_id == project.id)))
        .scalars()
        .all()
    )
    files_by_path = {f.path: f for f in files}

    verified_list: list[VerifiedCitation] = []
    valid_count = 0
    rejected_count = 0
    has_fallback = False

    for cand in candidates:
        norm_path = _PATH_PREFIX_RE.sub("", cand.file_path.strip())
        sf = files_by_path.get(cand.file_path) or files_by_path.get(norm_path)
        if sf is None:
            rejected_count += 1
            verified_list.append(
                VerifiedCitation(
                    file_path=cand.file_path,
                    symbol_name=cand.symbol_name,
                    line_start=cand.line_start,
                    line_end=cand.line_end,
                    quoted_snippet=cand.quoted_snippet,
                    verified=False,
                    verification_note="File path not found at analyzed commit.",
                    permalink_url=None,
                )
            )
            continue

        lines = sf.content.splitlines()
        cleaned_snippet = _LINE_PREFIX_RE.sub("", cand.quoted_snippet)
        candidate_needles = [
            n for n in (_normalize_ws(cand.quoted_snippet), _normalize_ws(cleaned_snippet)) if n
        ]

        matched_start = cand.line_start
        matched_end = min(len(lines), cand.line_end)
        matched = False

        if 1 <= cand.line_start <= cand.line_end and cand.line_start <= len(lines):
            win_start = max(1, cand.line_start - 5)
            win_end = min(len(lines), cand.line_end + 5)
            window_text = _normalize_ws("\n".join(lines[win_start - 1 : win_end]))
            if any(n in window_text for n in candidate_needles):
                matched = True

        if not matched:
            for n in candidate_needles:
                located = _find_snippet_line_range(lines, n)
                if located is not None:
                    matched_start, matched_end = located
                    matched = True
                    break

        if not matched:
            is_oob = (
                cand.line_start < 1
                or cand.line_end < cand.line_start
                or cand.line_start > len(lines)
            )
            rejected_count += 1
            verified_list.append(
                VerifiedCitation(
                    file_path=sf.path,
                    symbol_name=cand.symbol_name,
                    line_start=cand.line_start,
                    line_end=cand.line_end,
                    quoted_snippet=cand.quoted_snippet,
                    verified=False,
                    verification_note=(
                        "Line range is out of bounds for file."
                        if is_oob
                        else "Quoted snippet did not match source lines."
                    ),
                    permalink_url=None,
                )
            )
            continue

        if sf.is_fallback_parsed:
            has_fallback = True
        valid_count += 1
        permalink = None
        if project.analyzed_commit_sha:
            permalink = build_source_permalink(
                provider="gitlab" if project.provider == "gitlab" else "github",
                repo_url=project.repo_url,
                commit_sha=project.analyzed_commit_sha,
                file_path=sf.path,
                line_start=matched_start,
                line_end=matched_end,
            )
        verified_list.append(
            VerifiedCitation(
                file_path=sf.path,
                symbol_name=cand.symbol_name,
                line_start=matched_start,
                line_end=matched_end,
                quoted_snippet=cand.quoted_snippet,
                verified=True,
                verification_note="Verified at pinned commit.",
                permalink_url=permalink,
            )
        )

    confidence = claimed_confidence.lower()
    if confidence not in {"high", "medium", "low"}:
        confidence = "medium"

    if valid_count == 0:
        confidence = "low"
    elif rejected_count > 0 or has_fallback:
        if confidence == "high":
            confidence = "medium"
        elif confidence == "medium" and rejected_count >= valid_count:
            confidence = "low"

    return VerificationReport(
        citations=verified_list,
        valid_count=valid_count,
        rejected_count=rejected_count,
        adjusted_confidence=confidence,
        force_not_enough_evidence=(valid_count == 0 and not allow_empty_without_rejection),
    )
