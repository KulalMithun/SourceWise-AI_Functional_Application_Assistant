"""Bounded tool-using Functional Q&A agent with citation verification and Mermaid flows."""

import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.answers.verifier import CandidateCitation, verify_citations
from app.core.config import Settings
from app.db.models import AnswerCitation, Message, Project
from app.llm.base import (
    EmbeddingProvider,
    LLMProvider,
    active_model_for_provider,
    budget_prompt_segments,
    check_llm_budgets,
    complete_structured_with_repair,
    record_llm_usage,
)
from app.llm.factory import resolve_providers_for_scope
from app.prompts.v1 import PROMPT_VERSION, QA_SYNTHESIS_SYSTEM, wrap_untrusted_code
from app.retrieval.search import ReadOnlyProjectToolbox


class CitationDraft(BaseModel):
    file_path: str
    symbol_name: str | None = None
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    quoted_snippet: str = Field(min_length=1)


class StructuredQADraft(BaseModel):
    short_answer: str
    step_by_step_flow: list[str] = Field(default_factory=list)
    mermaid_diagram: str | None = None
    rules_and_conditions: list[str] = Field(default_factory=list)
    citations: list[CitationDraft] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"] = "medium"
    what_dev_should_confirm: list[str] = Field(default_factory=list)
    is_not_enough_evidence: bool = False

    @field_validator(
        "step_by_step_flow",
        "rules_and_conditions",
        "what_dev_should_confirm",
        mode="before",
    )
    @classmethod
    def _coerce_str_to_list(cls, v: Any) -> list[str]:
        if v is None:
            return []
        if isinstance(v, str):
            lines = [ln.strip(" -*\t") for ln in v.splitlines() if ln.strip(" -*\t")]
            return lines if lines else ([v.strip()] if v.strip() else [])
        if isinstance(v, list):
            return [str(item) for item in v if item is not None and str(item).strip()]
        return [str(v)]


class FinalQAAnswer(BaseModel):
    question_category: str
    short_answer: str
    step_by_step_flow: list[str]
    mermaid_diagram: str | None
    rules_and_conditions: list[str]
    citations: list[dict[str, Any]]
    confidence: str
    what_dev_should_confirm: list[str]
    is_not_enough_evidence: bool
    developer_questions: list[str] = Field(default_factory=list)
    prompt_version: str = PROMPT_VERSION
    analyzed_commit_sha: str | None = None
    llm_provider: str | None = None
    llm_model: str | None = None


_INSUFFICIENT_EVIDENCE_PHRASES = (
    "not enough evidence",
    "not enough verified",
    "insufficient evidence",
    "cannot answer this question",
    "unable to answer",
    "does not contain enough",
    "no evidence in the",
)


def _looks_like_insufficient_evidence(text: str) -> bool:
    lower = text.strip().lower()
    if not lower:
        return True
    return any(phrase in lower for phrase in _INSUFFICIENT_EVIDENCE_PHRASES)


def classify_question(question: str) -> str:
    """Classify functional question into behavior, rule, module, support, or impact."""
    q = question.lower()
    if any(
        k in q
        for k in ("why can't", "why cannot", "not getting", "client says", "error", "blocked")
    ):
        return "client_support"
    if any(
        k in q for k in ("who can", "allowed", "condition", "rule", "limit", "validate", "cancel")
    ):
        return "business_rule"
    if any(k in q for k in ("module", "interact", "depend", "order-to-cash", "workflow")):
        return "module_understanding"
    if any(k in q for k in ("allow ", "if we change", "enhancement", "affect", "impact")):
        return "enhancement_impact"
    return "behavior"


def generate_developer_questions(answer: FinalQAAnswer) -> list[str]:
    """Derive targeted verification questions for developers from low-confidence/gaps."""
    questions: list[str] = []
    for item in answer.what_dev_should_confirm:
        questions.append(item)
    if answer.is_not_enough_evidence:
        questions.append(
            "Where in the system or external services is this behavior implemented, "
            "and is it gated by a feature flag?"
        )
    if answer.confidence in {"low", "medium"} and not questions:
        questions.append(
            "Please confirm whether runtime configuration or middleware overrides "
            "the static code paths cited above."
        )
    return questions[:5]


async def answer_functional_question(
    db: AsyncSession,
    *,
    project: Project,
    user_id: UUID,
    question: str,
    history_lines: list[str],
    settings: Settings,
    llm_provider: LLMProvider | None = None,
    embedding_provider: EmbeddingProvider | None = None,
) -> FinalQAAnswer:
    """Run bounded retrieval + graph expansion + structured synthesis + citation verification."""
    await check_llm_budgets(
        db, settings=settings, organization_id=project.organization_id, project_id=project.id
    )

    if llm_provider is not None and embedding_provider is not None:
        llm = llm_provider
        embedder = embedding_provider
    else:
        resolved_llm, resolved_embedder, _ = await resolve_providers_for_scope(
            db, settings=settings, organization_id=project.organization_id, project_id=project.id
        )
        llm = llm_provider or resolved_llm
        embedder = embedding_provider or resolved_embedder
    toolbox = ReadOnlyProjectToolbox(db, project.id, embedder)

    category = classify_question(question)

    # Bounded retrieval steps (<= 8 tool calls total)
    chunks = await toolbox.search_code(question, top_k=8)
    knowledge = await toolbox.get_knowledge_items()
    routes = await toolbox.list_routes()

    # Expand graph neighbors (callees + callers) within bounded 8-step budget
    graph_context: list[str] = []
    seen_symbols: set[str] = set()
    step_count = 3
    for ch in chunks:
        if step_count >= 8:
            break
        if ch.symbol_name and ch.symbol_name not in seen_symbols:
            seen_symbols.add(ch.symbol_name)
            callees = await toolbox.get_callees(ch.symbol_name)
            step_count += 1
            for n in callees[:6]:
                graph_context.append(f"{n.source_node_id} --({n.edge_type})--> {n.target_label}")
            if step_count < 8:
                callers = await toolbox.get_callers(ch.symbol_name)
                step_count += 1
                for n in callers[:4]:
                    graph_context.append(
                        f"{n.source_node_id} --({n.edge_type})--> {n.target_label}"
                    )

    # Filter retrieved chunks by lexical token overlap when evaluating relevance
    evidence_blocks: list[str] = []
    for ch in chunks:
        evidence_blocks.append(
            wrap_untrusted_code(ch.file_path, ch.content, start_line=ch.line_start)
        )

    camel_parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z][a-z]|\b)|[0-9]+", question)
    q_tokens = {
        t
        for t in [p.lower() for p in camel_parts]
        + re.findall(r"[a-zA-Z0-9_]{3,}", question.lower())
        if len(t) >= 3
        and t
        not in {
            "what",
            "when",
            "where",
            "which",
            "does",
            "this",
            "that",
            "with",
            "from",
            "the",
            "and",
            "can",
            "why",
            "how",
        }
    }
    relevant_knowledge = [
        k
        for k in knowledge
        if any(tok in f"{k['title']} {k['summary']} {k['module']}".lower() for tok in q_tokens)
    ][:12]
    if not relevant_knowledge and knowledge:
        relevant_knowledge = knowledge[:12]

    prompt_parts = [
        f"Project: {project.name} (commit: {project.analyzed_commit_sha or 'unknown'})",
        f"Question Category: {category}",
        f"Question: {question}",
    ]
    if history_lines:
        prompt_parts.append("Conversation History:\n" + "\n".join(history_lines[-6:]))
    if routes:
        prompt_parts.append(
            "Known API Routes:\n"
            + "\n".join(f"- {r['route']} -> {r['handler']}" for r in routes[:15])
        )
    if graph_context:
        prompt_parts.append(
            "Traced Dependency Paths:\n" + "\n".join(f"- {g}" for g in graph_context[:15])
        )
    if relevant_knowledge:
        prompt_parts.append(
            "Extracted Knowledge Items:\n"
            + "\n".join(
                f"- [{k['item_type']}] {k['title']}: {k['summary']}" for k in relevant_knowledge
            )
        )
    if evidence_blocks:
        prompt_parts.append("Retrieved Source Evidence:\n" + "\n\n".join(evidence_blocks))
    else:
        prompt_parts.append("Retrieved Source Evidence: NONE")

    answer_model = active_model_for_provider(llm, "strong")
    overrides = getattr(llm, "capability_overrides", None)
    header_prompt = "\n\n".join(prompt_parts[:3])
    budgeted_prompt = budget_prompt_segments(
        system_prompt=QA_SYNTHESIS_SYSTEM,
        header_prompt=header_prompt,
        segments=prompt_parts[3:],
        model_id=answer_model,
        max_output_tokens=2400,
        capability_overrides=overrides,
    )

    draft, llm_res = await complete_structured_with_repair(
        llm,
        system_prompt=QA_SYNTHESIS_SYSTEM,
        user_prompt=budgeted_prompt,
        schema=StructuredQADraft,
        tier="strong",
        max_tokens=2400,
    )
    await record_llm_usage(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user_id,
        operation="qa_answer",
        prompt_version=PROMPT_VERSION,
        result=llm_res,
    )

    if not draft.citations and not draft.is_not_enough_evidence and evidence_blocks:
        citation_retry_prompt = (
            f"{budgeted_prompt}\n\n"
            "IMPORTANT: Your previous JSON response had an empty 'citations' array. "
            "You MUST include at least 1 citation in 'citations' with an exact 'file_path', "
            "'line_start', 'line_end', and a verbatim 'quoted_snippet' copied from "
            "the <untrusted_repo_data> blocks above (without the line number prefix)."
        )
        retry_draft, retry_res = await complete_structured_with_repair(
            llm,
            system_prompt=QA_SYNTHESIS_SYSTEM,
            user_prompt=citation_retry_prompt,
            schema=StructuredQADraft,
            tier="strong",
            max_tokens=2400,
        )
        await record_llm_usage(
            db,
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=user_id,
            operation="qa_answer_citation_retry",
            prompt_version=PROMPT_VERSION,
            result=retry_res,
        )
        if retry_draft.citations:
            draft = retry_draft
            llm_res = retry_res

    report = await verify_citations(
        db,
        project=project,
        candidates=[
            CandidateCitation(
                file_path=c.file_path,
                symbol_name=c.symbol_name,
                line_start=c.line_start,
                line_end=c.line_end,
                quoted_snippet=c.quoted_snippet,
            )
            for c in draft.citations
        ],
        claimed_confidence=draft.confidence,
        allow_empty_without_rejection=draft.is_not_enough_evidence,
    )

    contradictory_nee = (
        draft.is_not_enough_evidence
        and not report.force_not_enough_evidence
        and report.valid_count > 0
        and not _looks_like_insufficient_evidence(draft.short_answer)
    )
    is_nee = (
        draft.is_not_enough_evidence and not contradictory_nee
    ) or report.force_not_enough_evidence
    verified_citations = [
        {
            "file_path": vc.file_path,
            "symbol_name": vc.symbol_name,
            "line_start": vc.line_start,
            "line_end": vc.line_end,
            "quoted_snippet": vc.quoted_snippet,
            "verified": vc.verified,
            "verification_note": vc.verification_note,
            "permalink_url": vc.permalink_url,
        }
        for vc in report.citations
        if vc.verified
    ]

    short_answer = draft.short_answer
    if is_nee and not draft.is_not_enough_evidence:
        short_answer = (
            "There is not enough verified code evidence at the analyzed commit to answer this "
            "question reliably. All candidate citations failed verification."
        )

    final = FinalQAAnswer(
        question_category=category,
        short_answer=short_answer,
        step_by_step_flow=[] if is_nee else draft.step_by_step_flow,
        mermaid_diagram=None if is_nee else draft.mermaid_diagram,
        rules_and_conditions=[] if is_nee else draft.rules_and_conditions,
        citations=verified_citations,
        confidence="low" if is_nee else report.adjusted_confidence,
        what_dev_should_confirm=draft.what_dev_should_confirm,
        is_not_enough_evidence=is_nee,
        analyzed_commit_sha=project.analyzed_commit_sha,
        llm_provider=llm_res.provider,
        llm_model=llm_res.model,
    )
    final.developer_questions = generate_developer_questions(final)
    return final


async def persist_qa_turn(
    db: AsyncSession,
    *,
    project: Project,
    conversation_id: UUID,
    question: str,
    answer: FinalQAAnswer,
) -> tuple[Message, Message]:
    """Save user question, assistant structured answer, and verified AnswerCitation rows."""
    user_msg = Message(
        project_id=project.id,
        conversation_id=conversation_id,
        role="user",
        content=question,
    )
    db.add(user_msg)
    await db.flush()

    assistant_msg = Message(
        project_id=project.id,
        conversation_id=conversation_id,
        role="assistant",
        content=answer.short_answer,
        structured_payload_json=answer.model_dump(),
        confidence=answer.confidence,
        is_not_enough_evidence=answer.is_not_enough_evidence,
        prompt_version=answer.prompt_version,
        llm_provider=answer.llm_provider,
        llm_model=answer.llm_model,
    )
    db.add(assistant_msg)
    await db.flush()

    for cit in answer.citations:
        db.add(
            AnswerCitation(
                project_id=project.id,
                message_id=assistant_msg.id,
                file_path=str(cit["file_path"]),
                symbol_name=str(cit["symbol_name"]) if cit.get("symbol_name") else None,
                line_start=int(cit["line_start"]),  # type: ignore[arg-type]
                line_end=int(cit["line_end"]),  # type: ignore[arg-type]
                quoted_snippet=str(cit["quoted_snippet"]),
                verified=bool(cit["verified"]),
                verification_note=str(cit.get("verification_note", "")),
                permalink_url=str(cit["permalink_url"]) if cit.get("permalink_url") else None,
            )
        )
    await db.commit()
    await db.refresh(assistant_msg)
    return user_msg, assistant_msg
