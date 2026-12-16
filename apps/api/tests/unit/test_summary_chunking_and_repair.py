"""Unit tests for JSON repair, chunked plain-language summarization, model & Markdown fallbacks."""

import json
import uuid
from typing import Any

import pytest
from app.analysis.summary_verifier import (
    PlainLanguageSummarySchema,
    generate_plain_language_summary,
)
from app.db.models import KnowledgeEvidence, KnowledgeItem, SourceFile
from app.ingestion.pipeline import FileEnrichmentSchema
from app.llm.base import (
    LLMEmptyResponseError,
    LLMRateLimitError,
    LLMResult,
    ModelTier,
    build_literal_json_example,
    complete_structured_with_repair,
    repair_json_text,
)
from pydantic import BaseModel


def _src(pid: uuid.UUID, path: str = "app/service.py", lines: int = 120) -> SourceFile:
    return SourceFile(
        project_id=pid,
        path=path,
        language="python",
        module_name="Orders",
        size_bytes=2000,
        line_count=lines,
        content="\n".join(f"# line {i}" for i in range(1, lines + 1)),
    )


def _item_and_ev(
    pid: uuid.UUID, idx: int, path: str = "app/service.py"
) -> tuple[KnowledgeItem, KnowledgeEvidence]:
    it = KnowledgeItem(
        id=uuid.uuid4(),
        project_id=pid,
        module_name="Orders",
        item_type="BusinessRule",
        title=f"Rule {idx}",
        summary=f"Order validation rule number {idx} enforces approval.",
        confidence=0.9,
    )
    ev = KnowledgeEvidence(
        project_id=pid,
        knowledge_item_id=it.id,
        file_path=path,
        line_start=1,
        line_end=20,
        snippet="validate order",
    )
    return it, ev


def test_repair_json_text_closes_truncated_list_and_trailing_comma() -> None:
    truncated = (
        '```json\n{"overview": [{"text": "Manages purchase orders.", '
        '"evidence": [{"file_path": "app/service.py", "line_start": 1, "line_end": 10},],'
        '"unclosed'
    )
    repaired = repair_json_text(truncated)
    data = json.loads(repaired)
    assert data["overview"][0]["text"] == "Manages purchase orders."
    assert data["overview"][0]["evidence"][0]["line_end"] == 10


class _SimpleSchema(BaseModel):
    answer: str


class _BrokenJSONLLM:
    provider_name = "small-free"

    def __init__(self) -> None:
        self.calls = 0

    def model_for(self, tier: ModelTier) -> str:
        _ = tier
        return "meta/muse-ember-1.1:free"

    async def complete(self, **kwargs: Any) -> LLMResult:
        _ = kwargs
        self.calls += 1
        return LLMResult(
            text="not valid json at all",
            provider=self.provider_name,
            model="meta/muse-ember-1.1:free",
            input_tokens=10,
            output_tokens=10,
            estimated_cost_usd=0.0,
        )


class _CapableFallbackLLM:
    provider_name = "fallback-strong"

    def __init__(self) -> None:
        self.calls = 0

    def model_for(self, tier: ModelTier) -> str:
        _ = tier
        return "gpt-4o-mini"

    async def complete(self, **kwargs: Any) -> LLMResult:
        _ = kwargs
        self.calls += 1
        return LLMResult(
            text='{"answer": "Recovered by fallback"}',
            provider=self.provider_name,
            model="gpt-4o-mini",
            input_tokens=10,
            output_tokens=10,
            estimated_cost_usd=0.0,
        )


@pytest.mark.asyncio
async def test_complete_structured_switches_to_fallback_after_two_json_failures() -> None:
    primary = _BrokenJSONLLM()
    fallback = _CapableFallbackLLM()
    parsed, res = await complete_structured_with_repair(
        primary,
        system_prompt="Return JSON.",
        user_prompt="Hello",
        schema=_SimpleSchema,
        tier="strong",
        max_tokens=500,
        fallback_provider=fallback,
    )
    assert primary.calls == 2
    assert fallback.calls == 1
    assert parsed.answer == "Recovered by fallback"
    assert res.provider == "fallback-strong"


class _ChunkingAndMarkdownLLM:
    """Simulates a weak model: truncates 1st chunk, fails JSON, succeeds in Markdown fallback."""

    provider_name = "weak-free"

    def __init__(self) -> None:
        self.chunk_calls = 0
        self.json_calls = 0
        self.markdown_calls = 0
        self.max_tokens_seen: list[int] = []

    def model_for(self, tier: ModelTier) -> str:
        _ = tier
        return "meta/muse-ember-1.1:free"

    async def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
        json_mode: bool = False,
        on_rate_limit_wait: Any = None,
    ) -> LLMResult:
        _ = (tier, temperature, json_mode, on_rate_limit_wait)
        self.max_tokens_seen.append(max_tokens)
        if "Chunk " in user_prompt:
            self.chunk_calls += 1
            # First chunk call simulates hitting max_tokens so sub-splitting triggers
            finish = "length" if self.chunk_calls == 1 else "stop"
            return LLMResult(
                text="- Orders require approval [ev: app/service.py:L1-L20]",
                provider=self.provider_name,
                model="meta/muse-ember-1.1:free",
                input_tokens=10,
                output_tokens=10,
                estimated_cost_usd=0.0,
                finish_reason=finish,
            )
        if "Respond strictly with JSON" in user_prompt or "Return ONLY valid JSON" in user_prompt:
            self.json_calls += 1
            return LLMResult(
                text="{broken json",
                provider=self.provider_name,
                model="meta/muse-ember-1.1:free",
                input_tokens=10,
                output_tokens=10,
                estimated_cost_usd=0.0,
            )
        self.markdown_calls += 1
        md = """
## Overview
- Manages customer orders and approval checks [ev: app/service.py:L1-L20]
- Tracks order status from draft to approved [ev: app/service.py:L1-L20]
- Prevents unapproved orders from shipping [ev: app/service.py:L1-L20]

## Roles
- Manager: Approves high-value orders [ev: app/service.py:L1-L20]

## Capabilities
- Submit and review purchase orders [ev: app/service.py:L1-L20]

## Main Process
1. User creates a draft order [ev: app/service.py:L1-L20]
2. System checks order total [ev: app/service.py:L1-L20]
3. Manager reviews flagged order [ev: app/service.py:L1-L20]
4. System records approval decision [ev: app/service.py:L1-L20]
5. Order proceeds to fulfillment [ev: app/service.py:L1-L20]
"""
        return LLMResult(
            text=md,
            provider=self.provider_name,
            model="meta/muse-ember-1.1:free",
            input_tokens=10,
            output_tokens=50,
            estimated_cost_usd=0.0,
        )


@pytest.mark.asyncio
async def test_plain_summary_chunks_subsplits_and_falls_back_to_markdown() -> None:
    pid = uuid.uuid4()
    sf = _src(pid)
    items: list[KnowledgeItem] = []
    ev_by_item: dict[Any, list[KnowledgeEvidence]] = {}
    for idx in range(15):
        it, ev = _item_and_ev(pid, idx)
        items.append(it)
        ev_by_item[it.id] = [ev]

    llm = _ChunkingAndMarkdownLLM()
    summary, results = await generate_plain_language_summary(
        llm=llm,
        project_name="Peblo",
        commit_sha="abc123",
        items=items,
        ev_by_item=ev_by_item,
        src_by_path={sf.path: sf},
    )
    assert isinstance(summary, PlainLanguageSummarySchema)
    assert llm.chunk_calls >= 3  # 2 initial chunks + sub-split on length
    assert llm.json_calls == 2
    assert llm.markdown_calls == 1
    assert len(summary.overview) >= 3
    assert len(summary.main_process) >= 5
    assert all(m > 0 for m in llm.max_tokens_seen)
    assert len(results) == llm.chunk_calls + llm.markdown_calls


class _EmptyLLM:
    provider_name = "empty-free"

    def model_for(self, tier: ModelTier) -> str:
        _ = tier
        return "meta/muse-ember-1.1:free"

    async def complete(self, **kwargs: Any) -> LLMResult:
        _ = kwargs
        return LLMResult(
            text="   ",
            provider=self.provider_name,
            model="meta/muse-ember-1.1:free",
            input_tokens=5,
            output_tokens=0,
            estimated_cost_usd=0.0,
        )


class _RateLimitedLLM:
    provider_name = "throttled-free"

    def model_for(self, tier: ModelTier) -> str:
        _ = tier
        return "meta/muse-ember-1.1:free"

    async def complete(self, **kwargs: Any) -> LLMResult:
        _ = kwargs
        raise LLMRateLimitError("Failed after 3 attempts: Provider Rate Limit Exceeded")


@pytest.mark.asyncio
async def test_empty_response_raises_explicit_error_not_pydantic_eof() -> None:
    with pytest.raises(LLMEmptyResponseError, match="empty response"):
        await complete_structured_with_repair(
            _EmptyLLM(),
            system_prompt="Return JSON.",
            user_prompt="Hello",
            schema=_SimpleSchema,
            tier="strong",
            max_tokens=200,
        )


@pytest.mark.asyncio
async def test_rate_limited_primary_falls_back_or_degrades_gracefully() -> None:
    pid = uuid.uuid4()
    sf = _src(pid)
    it, ev = _item_and_ev(pid, 1)

    with pytest.raises(LLMRateLimitError, match="Provider Rate Limit Exceeded"):
        await generate_plain_language_summary(
            llm=_RateLimitedLLM(),
            project_name="Peblo",
            commit_sha="abc123",
            items=[it],
            ev_by_item={it.id: [ev]},
            src_by_path={sf.path: sf},
        )


class _SchemaEchoThenValidLLM:
    provider_name = "ollama"

    def __init__(self) -> None:
        self.calls = 0
        self.prompts: list[str] = []

    def model_for(self, tier: ModelTier) -> str:
        _ = tier
        return "qwen2.5-coder:7b"

    async def complete(self, *, user_prompt: str, **kwargs: Any) -> LLMResult:
        _ = kwargs
        self.calls += 1
        self.prompts.append(user_prompt)
        if self.calls == 1:
            return LLMResult(
                text=(
                    '{"$defs": {}, "type": "object", '
                    '"properties": {"answer": {"type": "string"}}}'
                ),
                provider=self.provider_name,
                model="qwen2.5-coder:7b",
                input_tokens=10,
                output_tokens=10,
                estimated_cost_usd=0.0,
            )
        return LLMResult(
            text='{"answer": "Concrete data"}',
            provider=self.provider_name,
            model="qwen2.5-coder:7b",
            input_tokens=10,
            output_tokens=10,
            estimated_cost_usd=0.0,
        )


@pytest.mark.asyncio
async def test_literal_example_and_schema_echo_filter() -> None:
    example = build_literal_json_example(FileEnrichmentSchema)
    assert "$defs" not in example
    assert '"type": "object"' not in example
    assert '"file_summary"' in example

    # Missing/empty file_summary defaults cleanly
    parsed_fallback = FileEnrichmentSchema.model_validate({"items": []})
    assert parsed_fallback.file_summary == "Summary unavailable"
    parsed_empty = FileEnrichmentSchema.model_validate({"file_summary": "  ", "items": []})
    assert parsed_empty.file_summary == "Summary unavailable"

    llm = _SchemaEchoThenValidLLM()
    parsed, _ = await complete_structured_with_repair(
        llm,
        system_prompt="Extract data.",
        user_prompt="Analyze file.",
        schema=_SimpleSchema,
        tier="strong",
        max_tokens=500,
    )
    assert llm.calls == 2
    assert "$defs" not in llm.prompts[0].split("Analyze file.")[0]
    assert "JSON Schema definition" in llm.prompts[1]
    assert parsed.answer == "Concrete data"


def test_build_literal_json_example_respects_false_bool_default() -> None:
    from app.answers.agent import StructuredQADraft

    example_text = build_literal_json_example(StructuredQADraft)
    parsed = json.loads(example_text)
    assert parsed["is_not_enough_evidence"] is False
    assert parsed["confidence"] == "medium"
