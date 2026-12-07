"""Mandatory programmatic citation verifier ensuring every claim maps to real code at commit SHA."""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Project, SourceFile
from app.services.git_provider import build_source_permalink

_WS_RE = re.compile(r"\s+")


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
        sf = files_by_path.get(cand.file_path)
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
        if cand.line_start < 1 or cand.line_end < cand.line_start or cand.line_start > len(lines):
            rejected_count += 1
            verified_list.append(
                VerifiedCitation(
                    file_path=cand.file_path,
                    symbol_name=cand.symbol_name,
                    line_start=cand.line_start,
                    line_end=cand.line_end,
                    quoted_snippet=cand.quoted_snippet,
                    verified=False,
                    verification_note="Line range is out of bounds for file.",
                    permalink_url=None,
                )
            )
            continue

        # Check verbatim snippet inside [line_start - 5, line_end + 5] window
        win_start = max(1, cand.line_start - 5)
        win_end = min(len(lines), cand.line_end + 5)
        window_text = _normalize_ws("\n".join(lines[win_start - 1 : win_end]))
        needle = _normalize_ws(cand.quoted_snippet)

        if not needle or needle not in window_text:
            rejected_count += 1
            verified_list.append(
                VerifiedCitation(
                    file_path=cand.file_path,
                    symbol_name=cand.symbol_name,
                    line_start=cand.line_start,
                    line_end=cand.line_end,
                    quoted_snippet=cand.quoted_snippet,
                    verified=False,
                    verification_note="Quoted snippet did not match source lines.",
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
                file_path=cand.file_path,
                line_start=cand.line_start,
                line_end=min(len(lines), cand.line_end),
            )
        verified_list.append(
            VerifiedCitation(
                file_path=cand.file_path,
                symbol_name=cand.symbol_name,
                line_start=cand.line_start,
                line_end=min(len(lines), cand.line_end),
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
