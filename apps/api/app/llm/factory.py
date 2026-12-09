"""Factory resolving env and DB-backed LLMProvider and EmbeddingProvider instances."""

import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import scrub_log_string
from app.core.security import TokenEncryptor
from app.core.ssrf import validate_llm_base_url
from app.db.models import LLMProviderConfig
from app.llm.anthropic_provider import AnthropicLLMProvider
from app.llm.base import (
    CircuitBreaker,
    EmbeddingProvider,
    FallbackLLMProvider,
    LLMProvider,
)
from app.llm.fake_provider import FakeEmbeddingProvider, FakeLLMProvider
from app.llm.openai_provider import (
    LocalEmbeddingProvider,
    OpenAICompatibleEmbeddingProvider,
    OpenAICompatibleProvider,
    VoyageEmbeddingProvider,
)
from app.llm.presets import (
    PRESETS_BY_ID,
    resolve_embedding_dimensions,
)
from app.llm.rate_limit import ProviderTokenBucket

_shared_breaker = CircuitBreaker()


@dataclass(frozen=True)
class ActiveLLMConfigInfo:
    """Non-sensitive summary of the effective LLM and embedding configuration."""

    configured: bool
    source: str
    config_id: str | None
    config_name: str
    provider: str
    bulk_model: str
    answer_model: str
    embedding_provider: str
    embedding_model: str
    embedding_dimensions: int


def _resolve_preset_base_url(preset_id: str, explicit_url: str | None) -> str:
    cleaned = (explicit_url or "").strip()
    if cleaned:
        return cleaned
    preset = PRESETS_BY_ID.get(preset_id)
    return preset.base_url if preset is not None else ""


def _build_llm_from_params(
    *,
    settings: Settings,
    provider_id: str,
    base_url: str | None,
    api_key: str | None,
    bulk_model: str,
    answer_model: str,
    capability_overrides: dict[str, dict[str, Any]] | None = None,
    redis_client: Redis | None = None,
    http_client: httpx.AsyncClient | None = None,
    validate_url: bool = True,
) -> LLMProvider:
    bucket = ProviderTokenBucket(redis_client)
    pid = provider_id.strip().lower()
    if pid == "fake":
        return FakeLLMProvider()
    if pid == "anthropic":
        return AnthropicLLMProvider(
            settings,
            api_key=api_key,
            bulk_model=bulk_model,
            answer_model=answer_model,
            capability_overrides=capability_overrides,
            breaker=_shared_breaker,
            token_bucket=bucket,
        )

    resolved_base = _resolve_preset_base_url(pid, base_url)
    return OpenAICompatibleProvider(
        settings,
        provider_name=pid,
        base_url=resolved_base,
        api_key=api_key,
        bulk_model=bulk_model,
        answer_model=answer_model,
        capability_overrides=capability_overrides,
        breaker=_shared_breaker,
        token_bucket=bucket,
        http_client=http_client,
        validate_url=validate_url,
    )


def _build_embedder_from_params(
    *,
    settings: Settings,
    embedding_provider: str,
    embedding_model: str,
    embedding_dimensions: int,
    base_url: str | None,
    api_key: str | None,
    http_client: httpx.AsyncClient | None = None,
    validate_url: bool = True,
) -> EmbeddingProvider:
    ep = embedding_provider.strip().lower()
    dims = resolve_embedding_dimensions(embedding_model, embedding_dimensions)
    if ep == "fake":
        fake_dims = 1536 if embedding_model in {"local-code-384", ""} else (dims or 1536)
        return FakeEmbeddingProvider(dimensions=fake_dims)
    if ep == "local":
        return LocalEmbeddingProvider(
            model_name=embedding_model or "local-code-384",
            dimensions=dims,
        )
    if ep == "voyage":
        return VoyageEmbeddingProvider(settings, api_key=api_key)

    resolved_base = _resolve_preset_base_url(ep, base_url)
    return OpenAICompatibleEmbeddingProvider(
        settings,
        provider_name=ep,
        base_url=resolved_base or None,
        api_key=api_key,
        model_name=embedding_model,
        dimensions=dims,
        http_client=http_client,
        validate_url=validate_url,
    )


def is_env_llm_configured(settings: Settings) -> bool:
    """Return True when environment settings provide a usable LLM provider."""
    pid = settings.llm_provider.strip().lower()
    if pid in {"fake", "ollama"}:
        return True
    if pid == "anthropic":
        return bool((settings.anthropic_api_key or settings.llm_api_key).strip())
    key = (settings.llm_api_key or settings.openai_api_key).strip()
    base = _resolve_preset_base_url(pid, settings.llm_base_url or settings.openai_base_url)
    return bool(key or base)


def env_active_config_info(settings: Settings) -> ActiveLLMConfigInfo:
    """Build ActiveLLMConfigInfo directly from environment Settings."""
    pid = settings.llm_provider.strip().lower()
    preset = PRESETS_BY_ID.get(pid)
    ep = settings.embedding_provider.strip().lower()
    if ep == "fake":
        em = "fake-hash-1536"
        dims = 1536
    else:
        em = settings.embedding_model or "local-code-384"
        dims = resolve_embedding_dimensions(em, settings.embedding_dimensions)
    return ActiveLLMConfigInfo(
        configured=is_env_llm_configured(settings),
        source="env",
        config_id=None,
        config_name=preset.name if preset else pid.title(),
        provider=pid,
        bulk_model=settings.llm_fast_model,
        answer_model=settings.llm_strong_model,
        embedding_provider=ep,
        embedding_model=em,
        embedding_dimensions=dims,
    )


def build_llm_provider(settings: Settings, *, redis_client: Redis | None = None) -> LLMProvider:
    """Instantiate configured LLMProvider from environment settings."""
    pid = settings.llm_provider.strip().lower()
    if pid == "fake":
        return FakeLLMProvider()
    if pid == "anthropic":
        primary: LLMProvider = _build_llm_from_params(
            settings=settings,
            provider_id="anthropic",
            base_url=None,
            api_key=settings.anthropic_api_key or settings.llm_api_key,
            bulk_model=settings.llm_fast_model,
            answer_model=settings.llm_strong_model,
            redis_client=redis_client,
        )
    else:
        primary = _build_llm_from_params(
            settings=settings,
            provider_id=pid,
            base_url=settings.llm_base_url or settings.openai_base_url,
            api_key=settings.llm_api_key or settings.openai_api_key,
            bulk_model=settings.llm_fast_model,
            answer_model=settings.llm_strong_model,
            redis_client=redis_client,
        )

    fb_pid = settings.llm_fallback_provider.strip().lower()
    if fb_pid:
        fb_model = settings.llm_fallback_model or settings.llm_strong_model
        fb_provider = _build_llm_from_params(
            settings=settings,
            provider_id=fb_pid,
            base_url=settings.llm_fallback_base_url,
            api_key=(
                settings.llm_fallback_api_key or settings.llm_api_key or settings.openai_api_key
            ),
            bulk_model=fb_model,
            answer_model=fb_model,
            redis_client=redis_client,
        )
        return FallbackLLMProvider(primary, fb_provider)
    return primary


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Instantiate configured EmbeddingProvider from environment settings."""
    ep = settings.embedding_provider.strip().lower()
    return _build_embedder_from_params(
        settings=settings,
        embedding_provider=ep,
        embedding_model=settings.embedding_model,
        embedding_dimensions=settings.embedding_dimensions,
        base_url=settings.embedding_base_url or settings.openai_base_url,
        api_key=settings.embedding_api_key or settings.llm_api_key or settings.openai_api_key,
    )


async def get_active_config_row(
    db: AsyncSession,
    *,
    organization_id: UUID,
    project_id: UUID | None = None,
) -> LLMProviderConfig | None:
    """Load highest-precedence active LLMProviderConfig (project override -> org default -> any)."""
    if project_id is not None:
        proj_cfg = (
            await db.execute(
                select(LLMProviderConfig)
                .where(
                    LLMProviderConfig.organization_id == organization_id,
                    LLMProviderConfig.project_id == project_id,
                    LLMProviderConfig.is_active.is_(True),
                )
                .order_by(LLMProviderConfig.is_default.desc(), LLMProviderConfig.updated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if proj_cfg is not None:
            return proj_cfg

    org_cfg = (
        await db.execute(
            select(LLMProviderConfig)
            .where(
                LLMProviderConfig.organization_id == organization_id,
                LLMProviderConfig.project_id.is_(None),
                LLMProviderConfig.is_active.is_(True),
            )
            .order_by(LLMProviderConfig.is_default.desc(), LLMProviderConfig.updated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return org_cfg


def _decrypt_optional(encryptor: TokenEncryptor, ciphertext: str | None) -> str | None:
    if not ciphertext:
        return None
    return encryptor.decrypt(ciphertext)


async def get_effective_llm_config_info(
    db: AsyncSession,
    *,
    settings: Settings,
    organization_id: UUID,
    project_id: UUID | None = None,
) -> ActiveLLMConfigInfo:
    """Return active non-sensitive LLM/embedding config summary for an org or project."""
    cfg = await get_active_config_row(db, organization_id=organization_id, project_id=project_id)
    if cfg is not None:
        preset = PRESETS_BY_ID.get(cfg.preset)
        configured = True
        if (
            preset is not None
            and preset.requires_api_key
            and not cfg.encrypted_api_key
            and settings.llm_provider != "fake"
        ):
            configured = False
        return ActiveLLMConfigInfo(
            configured=configured,
            source="project" if cfg.project_id else "organization",
            config_id=str(cfg.id),
            config_name=cfg.name,
            provider=cfg.preset,
            bulk_model=cfg.bulk_model,
            answer_model=cfg.answer_model,
            embedding_provider=cfg.embedding_provider,
            embedding_model=cfg.embedding_model,
            embedding_dimensions=cfg.embedding_dimensions,
        )
    return env_active_config_info(settings)


async def resolve_providers_for_scope(
    db: AsyncSession,
    *,
    settings: Settings,
    organization_id: UUID,
    project_id: UUID | None = None,
    redis_client: Redis | None = None,
) -> tuple[LLMProvider, EmbeddingProvider, ActiveLLMConfigInfo]:
    """Resolve DB-configured or environment-default LLMProvider and EmbeddingProvider."""
    cfg = await get_active_config_row(db, organization_id=organization_id, project_id=project_id)
    if cfg is None:
        info = env_active_config_info(settings)
        if not info.configured:
            raise AppError(
                status_code=503,
                title="AI Provider Not Configured",
                detail=(
                    "No AI provider API key is configured. Add a provider in Admin Settings "
                    "or configure environment variables."
                ),
            )
        return (
            build_llm_provider(settings, redis_client=redis_client),
            build_embedding_provider(settings),
            info,
        )

    encryptor = TokenEncryptor.from_settings(settings)
    raw_key = _decrypt_optional(encryptor, cfg.encrypted_api_key)
    raw_emb_key = _decrypt_optional(encryptor, cfg.encrypted_embedding_api_key)
    cap_overrides = cfg.capabilities_json if isinstance(cfg.capabilities_json, dict) else None

    primary = _build_llm_from_params(
        settings=settings,
        provider_id=cfg.preset,
        base_url=cfg.base_url,
        api_key=raw_key,
        bulk_model=cfg.bulk_model,
        answer_model=cfg.answer_model,
        capability_overrides=cap_overrides,
        redis_client=redis_client,
    )
    if cfg.fallback_preset:
        raw_fb_key = _decrypt_optional(encryptor, cfg.fallback_encrypted_api_key) or raw_key
        fb_model = cfg.fallback_model or cfg.answer_model
        fb_provider = _build_llm_from_params(
            settings=settings,
            provider_id=cfg.fallback_preset,
            base_url=cfg.fallback_base_url,
            api_key=raw_fb_key,
            bulk_model=fb_model,
            answer_model=fb_model,
            capability_overrides=cap_overrides,
            redis_client=redis_client,
        )
        llm: LLMProvider = FallbackLLMProvider(primary, fb_provider)
    else:
        llm = primary

    emb = _build_embedder_from_params(
        settings=settings,
        embedding_provider=cfg.embedding_provider,
        embedding_model=cfg.embedding_model,
        embedding_dimensions=cfg.embedding_dimensions,
        base_url=cfg.embedding_base_url or cfg.base_url,
        api_key=raw_emb_key or raw_key,
    )
    info = ActiveLLMConfigInfo(
        configured=True,
        source="project" if cfg.project_id else "organization",
        config_id=str(cfg.id),
        config_name=cfg.name,
        provider=cfg.preset,
        bulk_model=cfg.bulk_model,
        answer_model=cfg.answer_model,
        embedding_provider=cfg.embedding_provider,
        embedding_model=cfg.embedding_model,
        embedding_dimensions=cfg.embedding_dimensions,
    )
    return llm, emb, info


async def test_provider_connection(
    *,
    settings: Settings,
    preset: str,
    base_url: str | None,
    api_key: str | None,
    model: str,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Run a tiny test inference call and probe latency, tool support, and JSON mode."""
    resolved_base = _resolve_preset_base_url(preset, base_url)
    if preset not in {"anthropic", "fake"} and resolved_base:
        validate_llm_base_url(resolved_base, settings, resolve_dns=(http_client is None))

    provider = _build_llm_from_params(
        settings=settings,
        provider_id=preset,
        base_url=resolved_base,
        api_key=api_key,
        bulk_model=model,
        answer_model=model,
        http_client=http_client,
        validate_url=(http_client is None),
    )

    t0 = time.monotonic()
    basic_res = await provider.complete(
        system_prompt="Reply briefly.",
        user_prompt="Respond with the single word OK.",
        tier="strong",
        max_tokens=16,
    )
    latency_ms = basic_res.latency_ms or int((time.monotonic() - t0) * 1000)

    supports_json = False
    if isinstance(provider, OpenAICompatibleProvider):
        try:
            json_res = await provider.complete_chat(
                messages=[
                    {"role": "system", "content": "Return JSON only."},
                    {"role": "user", "content": 'Return {"ok": true}.'},
                ],
                model_override=model,
                max_tokens=32,
                json_mode=True,
            )
            supports_json = "{" in json_res.text and "ok" in json_res.text.lower()
        except Exception:
            supports_json = False

        supports_tools = False
        try:
            tool_res = await provider.complete_chat(
                messages=[
                    {"role": "system", "content": "Call the ping tool."},
                    {"role": "user", "content": "Run ping now."},
                ],
                model_override=model,
                max_tokens=32,
                tools=[
                    {
                        "type": "function",
                        "function": {
                            "name": "ping",
                            "description": "Health check tool",
                            "parameters": {"type": "object", "properties": {}},
                        },
                    }
                ],
            )
            supports_tools = len(tool_res.tool_calls) > 0
        except Exception:
            supports_tools = False
    else:
        supports_json = True
        supports_tools = True

    return {
        "ok": True,
        "provider": provider.provider_name,
        "model": model,
        "latency_ms": max(1, latency_ms),
        "supports_tools": supports_tools,
        "supports_json_mode": supports_json,
        "message": scrub_log_string(
            f"Connected to {provider.provider_name} ({model}) in {max(1, latency_ms)} ms."
        ),
    }
