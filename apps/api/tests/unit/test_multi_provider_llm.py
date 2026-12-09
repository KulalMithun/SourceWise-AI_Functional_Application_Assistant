"""Unit tests for OpenAICompatibleProvider, presets, token buckets, SSRF, and secrecy."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest
from app.core.config import Settings
from app.core.logging import configure_logging, get_logger, scrub_log_string
from app.core.ssrf import SSRFError, build_ssrf_safe_async_http_client, validate_llm_base_url
from app.llm.base import (
    CircuitBreaker,
    FallbackLLMProvider,
    budget_prompt_segments,
    complete_structured_with_repair,
)
from app.llm.fake_provider import FakeLLMProvider
from app.llm.openai_provider import (
    LocalEmbeddingProvider,
    OpenAICompatibleProvider,
)
from app.llm.presets import PRESETS_BY_ID, PRESETS_LAST_VERIFIED, mask_api_key_last4
from app.llm.rate_limit import ProviderTokenBucket, parse_rate_limit_wait_seconds
from pydantic import BaseModel


class _SampleSchema(BaseModel):
    answer: str
    score: int


@asynccontextmanager
async def _local_openai_server(handler) -> AsyncIterator[str]:  # type: ignore[no-untyped-def]
    """Start a minimal local HTTP server speaking HTTP/1.1 for OpenAI-compatible SDK tests."""

    async def _client_cb(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw_head = await reader.readuntil(b"\r\n\r\n")
        except asyncio.IncompleteReadError:
            writer.close()
            return
        head_lines = raw_head.decode("utf-8", errors="replace").split("\r\n")
        request_line = head_lines[0]
        parts = request_line.split(" ")
        method = parts[0] if parts else "GET"
        path = parts[1] if len(parts) > 1 else "/"
        headers: dict[str, str] = {}
        content_len = 0
        for line in head_lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
                if k.strip().lower() == "content-length":
                    content_len = int(v.strip())
        body_bytes = await reader.readexactly(content_len) if content_len > 0 else b""
        payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        status_code, resp_headers, resp_body = handler(method, path, headers, payload)

        reason = {
            200: "OK",
            302: "Found",
            400: "Bad Request",
            429: "Too Many Requests",
        }.get(status_code, "Error")
        resp_lines = [f"HTTP/1.1 {status_code} {reason}"]
        body_out = resp_body.encode("utf-8") if isinstance(resp_body, str) else resp_body
        merged_headers = {
            "Connection": "close",
            "Content-Length": str(len(body_out)),
            **resp_headers,
        }
        for hk, hv in merged_headers.items():
            resp_lines.append(f"{hk}: {hv}")
        writer.write(("\r\n".join(resp_lines) + "\r\n\r\n").encode("utf-8") + body_out)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(_client_cb, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}/v1"
    finally:
        server.close()
        await server.wait_closed()


def test_presets_cover_all_required_providers_and_verified_date() -> None:
    expected = {
        "anthropic",
        "groq",
        "openrouter",
        "together",
        "fireworks",
        "deepseek",
        "mistral",
        "gemini",
        "zai",
        "ollama",
        "custom",
    }
    assert expected.issubset(set(PRESETS_BY_ID.keys()))
    assert PRESETS_LAST_VERIFIED == "2026-12-09"
    assert PRESETS_BY_ID["groq"].base_url == "https://api.groq.com/openai/v1"
    assert PRESETS_BY_ID["openrouter"].base_url == "https://openrouter.ai/api/v1"
    assert PRESETS_BY_ID["ollama"].base_url == "http://localhost:11434/v1"


async def test_openai_compatible_streaming_and_stream_options_fallback(
    test_settings: Settings,
) -> None:
    seen_payloads: list[dict[str, object]] = []

    def handler(_method: str, _path: str, _headers: dict[str, str], body: dict[str, object]):  # type: ignore[no-untyped-def]
        seen_payloads.append(body)
        if "stream_options" in body:
            return (
                400,
                {"Content-Type": "application/json"},
                json.dumps({"error": {"message": "stream_options not supported"}}),
            )
        c1 = json.dumps(
            {
                "id": "c1",
                "object": "chat.completion.chunk",
                "choices": [{"index": 0, "delta": {"content": "Hello "}}],
            }
        )
        c2 = json.dumps(
            {
                "id": "c1",
                "object": "chat.completion.chunk",
                "choices": [{"index": 0, "delta": {"content": "SourceWise"}}],
            }
        )
        sse = f"data: {c1}\n\ndata: {c2}\n\ndata: [DONE]\n\n"
        return 200, {"Content-Type": "text/event-stream"}, sse

    async with _local_openai_server(handler) as base_url:
        provider = OpenAICompatibleProvider(
            test_settings,
            provider_name="custom",
            base_url=base_url,
            api_key="test-key",
            bulk_model="custom-model",
            answer_model="custom-model",
            validate_url=False,
        )
        chunks: list[str] = []
        async for part in provider.stream(system_prompt="sys", user_prompt="hi"):
            chunks.append(part)
        await provider.close()

    assert "".join(chunks) == "Hello SourceWise"
    assert len(seen_payloads) == 2


async def test_openai_compatible_tool_calls_and_missing_capability_downgrade(
    test_settings: Settings,
) -> None:
    call_idx = 0

    def handler(_method: str, _path: str, _headers: dict[str, str], body: dict[str, object]):  # type: ignore[no-untyped-def]
        nonlocal call_idx
        call_idx += 1
        if body.get("model") == "model-with-tools":
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "id": "cmpl-1",
                        "object": "chat.completion",
                        "choices": [
                            {
                                "index": 0,
                                "finish_reason": "tool_calls",
                                "message": {
                                    "role": "assistant",
                                    "content": "",
                                    "tool_calls": [
                                        {
                                            "id": "call_1",
                                            "type": "function",
                                            "function": {
                                                "name": "ping",
                                                "arguments": '{"check": true}',
                                            },
                                        }
                                    ],
                                },
                            }
                        ],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 8},
                    }
                ),
            )
        if "tools" in body:
            return (
                400,
                {"Content-Type": "application/json"},
                json.dumps({"error": {"message": "tools are not supported"}}),
            )
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps(
                {
                    "id": "cmpl-2",
                    "object": "chat.completion",
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {"role": "assistant", "content": "Downgraded text answer"},
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                }
            ),
        )

    async with _local_openai_server(handler) as base_url:
        provider = OpenAICompatibleProvider(
            test_settings,
            provider_name="groq",
            base_url=base_url,
            api_key="gsk_fake_test_key_1234567890",
            bulk_model="model-no-tools",
            answer_model="model-with-tools",
            validate_url=False,
        )
        res_tools = await provider.complete_chat(
            messages=[{"role": "user", "content": "ping"}],
            tier="strong",
            tools=[{"type": "function", "function": {"name": "ping", "parameters": {}}}],
        )
        assert len(res_tools.tool_calls) == 1
        assert res_tools.tool_calls[0].name == "ping"

        res_fallback = await provider.complete_chat(
            messages=[{"role": "user", "content": "hello"}],
            tier="fast",
            tools=[{"type": "function", "function": {"name": "ping", "parameters": {}}}],
        )
        assert res_fallback.text == "Downgraded text answer"
        await provider.close()


async def test_openai_compatible_429_retry_after_and_malformed_json_repair(
    test_settings: Settings,
) -> None:
    state = {"count": 0}
    waits: list[tuple[float, str]] = []

    def handler(_method: str, _path: str, _headers: dict[str, str], _body: dict[str, object]):  # type: ignore[no-untyped-def]
        state["count"] += 1
        n = state["count"]
        if n == 1:
            return (
                429,
                {"Content-Type": "application/json", "Retry-After": "0.05"},
                json.dumps({"error": {"message": "rate limit exceeded"}}),
            )
        if n == 2:
            # Malformed JSON triggers repair pass
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "id": "badjson",
                        "object": "chat.completion",
                        "choices": [
                            {
                                "index": 0,
                                "finish_reason": "stop",
                                "message": {"role": "assistant", "content": "{not valid json"},
                            }
                        ],
                        "usage": {"prompt_tokens": 20, "completion_tokens": 5},
                    }
                ),
            )
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps(
                {
                    "id": "goodjson",
                    "object": "chat.completion",
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {
                                "role": "assistant",
                                "content": '```json\n{"answer": "Verified", "score": 9}\n```',
                            },
                        }
                    ],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 12},
                }
            ),
        )

    async def on_wait(sec: float, reason: str) -> None:
        waits.append((sec, reason))

    async with _local_openai_server(handler) as base_url:
        provider = OpenAICompatibleProvider(
            test_settings,
            provider_name="groq",
            base_url=base_url,
            api_key="gsk_fake_test_key_9999999999",
            bulk_model="llama-3.1-8b-instant",
            answer_model="llama-3.3-70b-versatile",
            validate_url=False,
        )
        parsed, res = await complete_structured_with_repair(
            provider,
            system_prompt="Return JSON.",
            user_prompt="Test",
            schema=_SampleSchema,
            tier="strong",
            on_rate_limit_wait=on_wait,
        )
        await provider.close()

    assert parsed.answer == "Verified"
    assert parsed.score == 9
    assert res.provider == "groq"
    assert len(waits) == 1
    assert "rate limit" in waits[0][1].lower()


async def test_token_bucket_queues_and_fallback_provider_recovers(
    test_settings: Settings,
) -> None:
    bucket = ProviderTokenBucket(redis_client=None)
    waits: list[str] = []

    async def record_wait(_sec: float, reason: str) -> None:
        waits.append(reason)

    await bucket.acquire(
        provider="groq",
        model="llama-3.1-8b-instant",
        estimated_tokens=50,
        rpm_limit=1,
        tpm_limit=1000,
        on_wait=record_wait,
        max_total_wait_seconds=0.1,
    )
    await bucket.acquire(
        provider="groq",
        model="llama-3.1-8b-instant",
        estimated_tokens=50,
        rpm_limit=1,
        tpm_limit=1000,
        on_wait=record_wait,
        max_total_wait_seconds=0.15,
    )
    assert waits and "waiting for provider rate limit" in waits[0]

    broken_breaker = CircuitBreaker(failure_threshold=1, reset_timeout_seconds=60.0)
    broken_breaker.record_failure()
    primary = OpenAICompatibleProvider(
        test_settings,
        provider_name="openai",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        breaker=broken_breaker,
        validate_url=False,
    )
    fallback = FakeLLMProvider()
    chained = FallbackLLMProvider(primary, fallback)
    res = await chained.complete(system_prompt="sys", user_prompt="Question: credit limit")
    assert res.provider == "fake"
    await primary.close()


def test_ssrf_validation_and_redirect_blocking(test_settings: Settings) -> None:
    with pytest.raises(SSRFError, match="HTTPS"):
        validate_llm_base_url("http://api.example.com/v1", test_settings, resolve_dns=False)
    with pytest.raises(SSRFError):
        validate_llm_base_url("https://169.254.169.254/v1", test_settings, resolve_dns=False)
    with pytest.raises(SSRFError):
        validate_llm_base_url("https://10.0.0.5/v1", test_settings, resolve_dns=False)
    with pytest.raises(SSRFError):
        validate_llm_base_url("http://localhost:11434/v1", test_settings, resolve_dns=False)

    local_ok = Settings(app_env="test", allow_local_llm=True)
    assert (
        validate_llm_base_url("http://localhost:11434/v1", local_ok, resolve_dns=False)
        == "http://localhost:11434/v1"
    )
    assert (
        validate_llm_base_url("http://127.0.0.1:11434/v1", local_ok, resolve_dns=False)
        == "http://127.0.0.1:11434/v1"
    )
    # Private non-loopback stays blocked even when ALLOW_LOCAL_LLM=true
    with pytest.raises(SSRFError):
        validate_llm_base_url("http://192.168.1.50:11434/v1", local_ok, resolve_dns=False)


async def test_custom_http_client_blocks_redirects(test_settings: Settings) -> None:
    def redirect_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(redirect_handler),
        follow_redirects=False,
    ) as _:
        pass

    safe_client = build_ssrf_safe_async_http_client(timeout_seconds=5.0)
    safe_client._transport = httpx.MockTransport(redirect_handler)
    with pytest.raises(SSRFError, match="redirects"):
        await safe_client.post("https://custom.example.com/v1/chat/completions")
    await safe_client.aclose()


def test_key_masking_log_scrubbing_and_prompt_budgeting(capsys: pytest.CaptureFixture[str]) -> None:
    assert mask_api_key_last4("gsk_abcdefghijklmnop1234") == "1234"
    secret = "gsk_super_secret_token_abcd123456"
    scrubbed = scrub_log_string(f"Authorization failed for key {secret}")
    assert secret not in scrubbed

    configure_logging("INFO")
    log = get_logger("test.secret")
    log.info("provider_error", api_key=secret, detail=f"Failed with {secret}")
    captured = capsys.readouterr()
    assert secret not in captured.out
    assert secret not in captured.err

    budgeted = budget_prompt_segments(
        system_prompt="System",
        header_prompt="Header",
        segments=["chunk " + ("A" * 8000), "chunk " + ("B" * 8000)],
        model_id="llama-3.1-8b-instant",
        max_output_tokens=1000,
        capability_overrides={"llama-3.1-8b-instant": {"context_window": 2500}},
    )
    assert len(budgeted) < 12000


async def test_local_embedding_provider_produces_normalized_384d_vectors() -> None:
    emb = LocalEmbeddingProvider()
    assert emb.provider_name == "local"
    assert emb.model_name == "local-code-384"
    assert emb.dimensions == 384
    vecs = await emb.embed_texts(["customer credit limit check", "purchase order approval"])
    assert len(vecs) == 2
    assert len(vecs[0]) == 384
    assert any(abs(v) > 0 for v in vecs[0])

    assert parse_rate_limit_wait_seconds({"Retry-After": "2.5"}, attempt=0) >= 2.5
