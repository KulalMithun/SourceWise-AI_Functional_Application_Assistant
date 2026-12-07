"""Unit tests for programmatic CitationVerifier."""

from app.answers.verifier import CandidateCitation, verify_citations
from app.db.models import Organization, Project, SourceFile
from sqlalchemy.ext.asyncio import AsyncSession


async def test_citation_verifier_validates_and_rejects_hallucinations(
    db_session: AsyncSession,
) -> None:
    org = Organization(name="Org", slug="org-ver")
    db_session.add(org)
    await db_session.flush()

    project = Project(
        organization_id=org.id,
        name="ERP",
        slug="erp-ver",
        provider="github",
        repo_url="https://github.com/northstar/erp",
        default_branch="main",
        analyzed_commit_sha="abc1234",
        status="ready",
    )
    db_session.add(project)
    await db_session.flush()

    sf = SourceFile(
        project_id=project.id,
        path="backend/sales/order_service.py",
        language="python",
        module_name="sales",
        content_hash="deadbeef",
        line_count=4,
        size_bytes=120,
        content=(
            "def submit_order():\n"
            "    if projected_balance > customer.credit_limit:\n"
            "        raise CreditLimitExceededError('limit')\n"
            "    return True\n"
        ),
    )
    db_session.add(sf)
    await db_session.commit()

    report = await verify_citations(
        db_session,
        project=project,
        candidates=[
            CandidateCitation(
                file_path="backend/sales/order_service.py",
                symbol_name="submit_order",
                line_start=2,
                line_end=3,
                quoted_snippet="raise CreditLimitExceededError('limit')",
            ),
            CandidateCitation(
                file_path="backend/nonexistent.py",
                symbol_name="fake",
                line_start=1,
                line_end=2,
                quoted_snippet="does not exist",
            ),
            CandidateCitation(
                file_path="backend/sales/order_service.py",
                symbol_name="submit_order",
                line_start=2,
                line_end=3,
                quoted_snippet="hallucinated_ceo_approval_check()",
            ),
        ],
        claimed_confidence="high",
    )

    assert report.valid_count == 1
    assert report.rejected_count == 2
    assert report.adjusted_confidence == "medium"
    assert report.force_not_enough_evidence is False
    assert (
        report.citations[0].permalink_url
        == "https://github.com/northstar/erp/blob/abc1234/backend/sales/order_service.py#L2-L3"
    )

    # All invalid -> force_not_enough_evidence
    empty_report = await verify_citations(
        db_session,
        project=project,
        candidates=[
            CandidateCitation(
                file_path="backend/nonexistent.py",
                symbol_name="x",
                line_start=1,
                line_end=1,
                quoted_snippet="nope",
            )
        ],
        claimed_confidence="high",
    )
    assert empty_report.valid_count == 0
    assert empty_report.force_not_enough_evidence is True
    assert empty_report.adjusted_confidence == "low"
