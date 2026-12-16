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


async def test_answer_functional_question_overrides_contradictory_nee_when_verified(
    db_session: AsyncSession,
) -> None:
    import json
    from typing import Any

    from app.answers.agent import answer_functional_question
    from app.core.config import Settings
    from app.db.models import Chunk, User
    from app.llm.base import LLMResult, ModelTier
    from app.llm.openai_provider import LocalEmbeddingProvider

    org = Organization(name="Org QA", slug="org-qa-nee")
    db_session.add(org)
    await db_session.flush()

    user = User(
        organization_id=org.id,
        email="qa-nee@example.com",
        full_name="QA Tester",
        password_hash="hashed",
        role="admin",
    )
    db_session.add(user)
    await db_session.flush()

    project = Project(
        organization_id=org.id,
        name="ERP",
        slug="erp-qa-nee",
        provider="github",
        repo_url="https://github.com/northstar/erp",
        default_branch="main",
        analyzed_commit_sha="abc1234",
        status="ready",
    )
    db_session.add(project)
    await db_session.flush()

    code = (
        "def submit_order():\n"
        "    if projected_balance > customer.credit_limit:\n"
        "        raise CreditLimitExceededError('limit')\n"
        "    return True\n"
    )
    sf = SourceFile(
        project_id=project.id,
        path="backend/sales/order_service.py",
        language="python",
        module_name="sales",
        content_hash="deadbeef2",
        line_count=4,
        size_bytes=len(code),
        content=code,
    )
    db_session.add(sf)
    await db_session.flush()

    embedder = LocalEmbeddingProvider()
    vec = (await embedder.embed_texts([code]))[0]
    db_session.add(
        Chunk(
            project_id=project.id,
            source_file_id=sf.id,
            chunk_index=0,
            symbol_name="submit_order",
            file_path="backend/sales/order_service.py",
            content=code,
            content_hash="deadbeef2",
            line_start=1,
            line_end=4,
            embedding=vec,
        )
    )
    await db_session.commit()

    class _ContradictoryLLM:
        provider_name = "ollama"

        def __init__(self, short_answer: str) -> None:
            self._short_answer = short_answer

        def model_for(self, tier: ModelTier) -> str:
            _ = tier
            return "llama3.2"

        async def complete(self, **kwargs: Any) -> LLMResult:
            _ = kwargs
            payload = {
                "short_answer": self._short_answer,
                "step_by_step_flow": ["Check projected balance against credit limit."],
                "mermaid_diagram": None,
                "rules_and_conditions": ["Reject order if credit limit is exceeded."],
                "citations": [
                    {
                        "file_path": "backend/sales/order_service.py",
                        "symbol_name": "submit_order",
                        "line_start": 2,
                        "line_end": 3,
                        "quoted_snippet": "raise CreditLimitExceededError('limit')",
                    }
                ],
                "confidence": "medium",
                "what_dev_should_confirm": [],
                "is_not_enough_evidence": True,
            }
            return LLMResult(
                text=json.dumps(payload),
                provider="ollama",
                model="llama3.2",
                input_tokens=10,
                output_tokens=10,
                estimated_cost_usd=0.0,
            )

    settings = Settings()
    ans_ok = await answer_functional_question(
        db_session,
        project=project,
        user_id=user.id,
        question="What happens when submit_order exceeds credit limit?",
        history_lines=[],
        settings=settings,
        llm_provider=_ContradictoryLLM(
            "Submitting an order raises CreditLimitExceededError when projected "
            "balance exceeds the customer credit limit."
        ),
        embedding_provider=embedder,
    )
    assert ans_ok.is_not_enough_evidence is False
    assert len(ans_ok.citations) == 1
    assert ans_ok.step_by_step_flow == ["Check projected balance against credit limit."]

    ans_nee = await answer_functional_question(
        db_session,
        project=project,
        user_id=user.id,
        question="What happens when submit_order exceeds credit limit?",
        history_lines=[],
        settings=settings,
        llm_provider=_ContradictoryLLM(
            "There is not enough evidence in the codebase to answer this question."
        ),
        embedding_provider=embedder,
    )
    assert ans_nee.is_not_enough_evidence is True


async def test_citation_verifier_normalizes_path_line_prefix_and_drifted_lines(
    db_session: AsyncSession,
) -> None:
    org = Organization(name="Org Norm", slug="org-norm")
    db_session.add(org)
    await db_session.flush()

    project = Project(
        organization_id=org.id,
        name="ERP",
        slug="erp-norm",
        provider="github",
        repo_url="https://github.com/northstar/erp",
        default_branch="main",
        analyzed_commit_sha="abc1234",
        status="ready",
    )
    db_session.add(project)
    await db_session.flush()

    lines = [f"# padding {i}" for i in range(1, 20)] + [
        "def submit_order():",
        "    if projected_balance > customer.credit_limit:",
        "        raise CreditLimitExceededError('limit')",
        "    return True",
    ]
    sf = SourceFile(
        project_id=project.id,
        path="backend/sales/order_service.py",
        language="python",
        module_name="sales",
        content_hash="deadbeef3",
        line_count=len(lines),
        size_bytes=400,
        content="\n".join(lines),
    )
    db_session.add(sf)
    await db_session.commit()

    report = await verify_citations(
        db_session,
        project=project,
        candidates=[
            CandidateCitation(
                file_path="./backend/sales/order_service.py",
                symbol_name="submit_order",
                line_start=1,
                line_end=1,
                quoted_snippet="22: raise CreditLimitExceededError('limit')",
            )
        ],
        claimed_confidence="high",
    )
    assert report.valid_count == 1
    assert report.force_not_enough_evidence is False
    assert report.citations[0].file_path == "backend/sales/order_service.py"
    assert report.citations[0].line_start == 22
    assert report.citations[0].line_end == 22


async def test_answer_functional_question_retries_empty_citations(
    db_session: AsyncSession,
) -> None:
    import json
    from typing import Any

    from app.answers.agent import answer_functional_question
    from app.core.config import Settings
    from app.db.models import Chunk, User
    from app.llm.base import LLMResult, ModelTier
    from app.llm.openai_provider import LocalEmbeddingProvider

    org = Organization(name="Org Retry", slug="org-retry-cit")
    db_session.add(org)
    await db_session.flush()

    user = User(
        organization_id=org.id,
        email="retry-cit@example.com",
        full_name="Retry Tester",
        password_hash="hashed",
        role="admin",
    )
    db_session.add(user)
    await db_session.flush()

    project = Project(
        organization_id=org.id,
        name="ERP",
        slug="erp-retry-cit",
        provider="github",
        repo_url="https://github.com/northstar/erp",
        default_branch="main",
        analyzed_commit_sha="abc1234",
        status="ready",
    )
    db_session.add(project)
    await db_session.flush()

    code = (
        "def submit_order():\n"
        "    if projected_balance > customer.credit_limit:\n"
        "        raise CreditLimitExceededError('limit')\n"
        "    return True\n"
    )
    sf = SourceFile(
        project_id=project.id,
        path="backend/sales/order_service.py",
        language="python",
        module_name="sales",
        content_hash="deadbeef4",
        line_count=4,
        size_bytes=len(code),
        content=code,
    )
    db_session.add(sf)
    await db_session.flush()

    embedder = LocalEmbeddingProvider()
    vec = (await embedder.embed_texts([code]))[0]
    db_session.add(
        Chunk(
            project_id=project.id,
            source_file_id=sf.id,
            chunk_index=0,
            symbol_name="submit_order",
            file_path="backend/sales/order_service.py",
            content=code,
            content_hash="deadbeef4",
            line_start=1,
            line_end=4,
            embedding=vec,
        )
    )
    await db_session.commit()

    class _EmptyThenCitedLLM:
        provider_name = "ollama"

        def __init__(self) -> None:
            self.calls = 0

        def model_for(self, tier: ModelTier) -> str:
            _ = tier
            return "llama3.2"

        async def complete(self, **kwargs: Any) -> LLMResult:
            _ = kwargs
            self.calls += 1
            citations = (
                []
                if self.calls == 1
                else [
                    {
                        "file_path": "backend/sales/order_service.py",
                        "symbol_name": "submit_order",
                        "line_start": 2,
                        "line_end": 3,
                        "quoted_snippet": "raise CreditLimitExceededError('limit')",
                    }
                ]
            )
            payload = {
                "short_answer": "Submitting an order checks the customer credit limit.",
                "step_by_step_flow": ["Check credit limit."],
                "mermaid_diagram": None,
                "rules_and_conditions": ["Reject when credit limit is exceeded."],
                "citations": citations,
                "confidence": "medium",
                "what_dev_should_confirm": [],
                "is_not_enough_evidence": False,
            }
            return LLMResult(
                text=json.dumps(payload),
                provider="ollama",
                model="llama3.2",
                input_tokens=10,
                output_tokens=10,
                estimated_cost_usd=0.0,
            )

    llm = _EmptyThenCitedLLM()
    ans = await answer_functional_question(
        db_session,
        project=project,
        user_id=user.id,
        question="What happens when submit_order exceeds credit limit?",
        history_lines=[],
        settings=Settings(),
        llm_provider=llm,
        embedding_provider=embedder,
    )
    assert llm.calls == 2
    assert ans.is_not_enough_evidence is False
    assert len(ans.citations) == 1
