"""Verified LLM and embedding provider presets, capability defaults, and key masking."""

from dataclasses import dataclass
from typing import Any, Literal

PRESETS_LAST_VERIFIED = "2026-12-09"

AdapterKind = Literal["anthropic", "openai_compatible", "fake"]


@dataclass(frozen=True)
class ProviderPreset:
    """Metadata and defaults for an inference provider preset."""

    id: str
    name: str
    adapter_kind: AdapterKind
    base_url: str
    key_help_url: str
    default_bulk_model: str
    default_answer_model: str
    default_embedding_model: str | None
    requires_api_key: bool
    is_local: bool
    free_tier_note: str


@dataclass(frozen=True)
class ModelCapability:
    """Capabilities, rate-limit baselines, and token pricing for a model."""

    model_id: str
    context_window: int
    supports_tools: bool
    supports_json_mode: bool
    supports_streaming: bool
    input_price_per_million: float
    output_price_per_million: float
    rpm_limit: int = 60
    tpm_limit: int = 60000


PROVIDER_PRESETS: tuple[ProviderPreset, ...] = (
    ProviderPreset(
        id="anthropic",
        name="Anthropic",
        adapter_kind="anthropic",
        base_url="https://api.anthropic.com",
        key_help_url="https://console.anthropic.com/settings/keys",
        default_bulk_model="claude-3-5-haiku-latest",
        default_answer_model="claude-sonnet-4-20250514",
        default_embedding_model=None,
        requires_api_key=True,
        is_local=False,
        free_tier_note="Paid API billing; small starter credits may require console verification.",
    ),
    ProviderPreset(
        id="groq",
        name="Groq",
        adapter_kind="openai_compatible",
        base_url="https://api.groq.com/openai/v1",
        key_help_url="https://console.groq.com/keys",
        default_bulk_model="llama-3.1-8b-instant",
        default_answer_model="llama-3.3-70b-versatile",
        default_embedding_model=None,
        requires_api_key=True,
        is_local=False,
        free_tier_note=(
            "Free tier with no credit card; typical limits are ~30 RPM and "
            "6,000-12,000 TPM per model."
        ),
    ),
    ProviderPreset(
        id="openrouter",
        name="OpenRouter",
        adapter_kind="openai_compatible",
        base_url="https://openrouter.ai/api/v1",
        key_help_url="https://openrouter.ai/keys",
        default_bulk_model="openrouter/free",
        default_answer_model="meta-llama/llama-3.3-70b-instruct:free",
        default_embedding_model=None,
        requires_api_key=True,
        is_local=False,
        free_tier_note=(
            "Free router (`openrouter/free`) and `:free` models (~20 RPM, 50 RPD without credits)."
        ),
    ),
    ProviderPreset(
        id="together",
        name="Together AI",
        adapter_kind="openai_compatible",
        base_url="https://api.together.xyz/v1",
        key_help_url="https://api.together.xyz/settings/api-keys",
        default_bulk_model="meta-llama/Llama-3.3-70B-Instruct-Turbo",
        default_answer_model="deepseek-ai/DeepSeek-V3",
        default_embedding_model="BAAI/bge-large-en-v1.5",
        requires_api_key=True,
        is_local=False,
        free_tier_note="Trial credits on sign-up depending on account region and promotions.",
    ),
    ProviderPreset(
        id="fireworks",
        name="Fireworks AI",
        adapter_kind="openai_compatible",
        base_url="https://api.fireworks.ai/inference/v1",
        key_help_url="https://fireworks.ai/account/api-keys",
        default_bulk_model="accounts/fireworks/models/llama-v3p3-70b-instruct",
        default_answer_model="accounts/fireworks/models/qwen3-235b-a22b",
        default_embedding_model=None,
        requires_api_key=True,
        is_local=False,
        free_tier_note="Pay-as-you-go serverless billing with small trial balance on new accounts.",
    ),
    ProviderPreset(
        id="deepseek",
        name="DeepSeek",
        adapter_kind="openai_compatible",
        base_url="https://api.deepseek.com",
        key_help_url="https://platform.deepseek.com/api_keys",
        default_bulk_model="deepseek-chat",
        default_answer_model="deepseek-chat",
        default_embedding_model=None,
        requires_api_key=True,
        is_local=False,
        free_tier_note="Usage-based pricing; API access requires prepaid balance or promo credit.",
    ),
    ProviderPreset(
        id="mistral",
        name="Mistral AI",
        adapter_kind="openai_compatible",
        base_url="https://api.mistral.ai/v1",
        key_help_url="https://console.mistral.ai/api-keys",
        default_bulk_model="mistral-small-latest",
        default_answer_model="mistral-large-latest",
        default_embedding_model="mistral-embed",
        requires_api_key=True,
        is_local=False,
        free_tier_note="Experiment plan available with rate-limited free API key access.",
    ),
    ProviderPreset(
        id="gemini",
        name="Google Gemini (OpenAI endpoint)",
        adapter_kind="openai_compatible",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        key_help_url="https://aistudio.google.com/apikey",
        default_bulk_model="gemini-2.5-flash",
        default_answer_model="gemini-2.5-pro",
        default_embedding_model="text-embedding-004",
        requires_api_key=True,
        is_local=False,
        free_tier_note="Google AI Studio offers a rate-limited free tier on Flash and Pro models.",
    ),
    ProviderPreset(
        id="zai",
        name="Z.ai",
        adapter_kind="openai_compatible",
        base_url="https://api.z.ai/api/paas/v4/",
        key_help_url="https://docs.z.ai/",
        default_bulk_model="glm-5.3-flash",
        default_answer_model="glm-5.3",
        default_embedding_model=None,
        requires_api_key=True,
        is_local=False,
        free_tier_note="Pay-as-you-go API balance or GLM Coding Plan endpoint.",
    ),
    ProviderPreset(
        id="ollama",
        name="Ollama (local)",
        adapter_kind="openai_compatible",
        base_url="http://localhost:11434/v1",
        key_help_url="https://ollama.com/download",
        default_bulk_model="llama3.2",
        default_answer_model="qwen2.5-coder:7b",
        default_embedding_model="nomic-embed-text",
        requires_api_key=False,
        is_local=True,
        free_tier_note="Runs locally with zero API cost; requires ALLOW_LOCAL_LLM=true.",
    ),
    ProviderPreset(
        id="openai",
        name="OpenAI",
        adapter_kind="openai_compatible",
        base_url="https://api.openai.com/v1",
        key_help_url="https://platform.openai.com/api-keys",
        default_bulk_model="gpt-4o-mini",
        default_answer_model="gpt-4o",
        default_embedding_model="text-embedding-3-small",
        requires_api_key=True,
        is_local=False,
        free_tier_note="Paid API billing; standard usage limits depend on tier.",
    ),
    ProviderPreset(
        id="custom",
        name="Custom (OpenAI-compatible)",
        adapter_kind="openai_compatible",
        base_url="",
        key_help_url="",
        default_bulk_model="gpt-4o-mini",
        default_answer_model="gpt-4o",
        default_embedding_model=None,
        requires_api_key=True,
        is_local=False,
        free_tier_note="Custom HTTPS endpoint validated against SSRF rules.",
    ),
)

PRESETS_BY_ID: dict[str, ProviderPreset] = {preset.id: preset for preset in PROVIDER_PRESETS}


DEFAULT_MODEL_CAPABILITIES: dict[str, ModelCapability] = {
    "claude-3-5-haiku-latest": ModelCapability(
        model_id="claude-3-5-haiku-latest",
        context_window=200000,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.80,
        output_price_per_million=4.00,
        rpm_limit=50,
        tpm_limit=50000,
    ),
    "claude-sonnet-4-20250514": ModelCapability(
        model_id="claude-sonnet-4-20250514",
        context_window=200000,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=3.00,
        output_price_per_million=15.00,
        rpm_limit=50,
        tpm_limit=40000,
    ),
    "llama-3.1-8b-instant": ModelCapability(
        model_id="llama-3.1-8b-instant",
        context_window=131072,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.05,
        output_price_per_million=0.08,
        rpm_limit=30,
        tpm_limit=6000,
    ),
    "llama-3.3-70b-versatile": ModelCapability(
        model_id="llama-3.3-70b-versatile",
        context_window=131072,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.59,
        output_price_per_million=0.79,
        rpm_limit=30,
        tpm_limit=12000,
    ),
    "openrouter/free": ModelCapability(
        model_id="openrouter/free",
        context_window=65536,
        supports_tools=False,
        supports_json_mode=False,
        supports_streaming=True,
        input_price_per_million=0.0,
        output_price_per_million=0.0,
        rpm_limit=20,
        tpm_limit=20000,
    ),
    "meta-llama/llama-3.3-70b-instruct:free": ModelCapability(
        model_id="meta-llama/llama-3.3-70b-instruct:free",
        context_window=131072,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.0,
        output_price_per_million=0.0,
        rpm_limit=20,
        tpm_limit=20000,
    ),
    "meta-llama/Llama-3.3-70B-Instruct-Turbo": ModelCapability(
        model_id="meta-llama/Llama-3.3-70B-Instruct-Turbo",
        context_window=131072,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.88,
        output_price_per_million=0.88,
        rpm_limit=60,
        tpm_limit=60000,
    ),
    "deepseek-ai/DeepSeek-V3": ModelCapability(
        model_id="deepseek-ai/DeepSeek-V3",
        context_window=128000,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=1.25,
        output_price_per_million=1.25,
        rpm_limit=60,
        tpm_limit=60000,
    ),
    "accounts/fireworks/models/llama-v3p3-70b-instruct": ModelCapability(
        model_id="accounts/fireworks/models/llama-v3p3-70b-instruct",
        context_window=131072,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.90,
        output_price_per_million=0.90,
        rpm_limit=60,
        tpm_limit=60000,
    ),
    "accounts/fireworks/models/qwen3-235b-a22b": ModelCapability(
        model_id="accounts/fireworks/models/qwen3-235b-a22b",
        context_window=131072,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.22,
        output_price_per_million=0.88,
        rpm_limit=60,
        tpm_limit=60000,
    ),
    "deepseek-chat": ModelCapability(
        model_id="deepseek-chat",
        context_window=65536,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.27,
        output_price_per_million=1.10,
        rpm_limit=60,
        tpm_limit=60000,
    ),
    "mistral-small-latest": ModelCapability(
        model_id="mistral-small-latest",
        context_window=32768,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.10,
        output_price_per_million=0.30,
        rpm_limit=30,
        tpm_limit=30000,
    ),
    "mistral-large-latest": ModelCapability(
        model_id="mistral-large-latest",
        context_window=128000,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=2.00,
        output_price_per_million=6.00,
        rpm_limit=30,
        tpm_limit=30000,
    ),
    "gemini-2.5-flash": ModelCapability(
        model_id="gemini-2.5-flash",
        context_window=1048576,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.15,
        output_price_per_million=0.60,
        rpm_limit=15,
        tpm_limit=250000,
    ),
    "gemini-2.5-pro": ModelCapability(
        model_id="gemini-2.5-pro",
        context_window=1048576,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=1.25,
        output_price_per_million=10.00,
        rpm_limit=10,
        tpm_limit=250000,
    ),
    "glm-5.3-flash": ModelCapability(
        model_id="glm-5.3-flash",
        context_window=128000,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.10,
        output_price_per_million=0.10,
        rpm_limit=60,
        tpm_limit=60000,
    ),
    "glm-5.3": ModelCapability(
        model_id="glm-5.3",
        context_window=128000,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.60,
        output_price_per_million=2.00,
        rpm_limit=60,
        tpm_limit=60000,
    ),
    "llama3.2": ModelCapability(
        model_id="llama3.2",
        context_window=32768,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.0,
        output_price_per_million=0.0,
        rpm_limit=120,
        tpm_limit=200000,
    ),
    "qwen2.5-coder:7b": ModelCapability(
        model_id="qwen2.5-coder:7b",
        context_window=32768,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.0,
        output_price_per_million=0.0,
        rpm_limit=120,
        tpm_limit=200000,
    ),
    "gpt-4o-mini": ModelCapability(
        model_id="gpt-4o-mini",
        context_window=128000,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.15,
        output_price_per_million=0.60,
        rpm_limit=100,
        tpm_limit=200000,
    ),
    "gpt-4o": ModelCapability(
        model_id="gpt-4o",
        context_window=128000,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=2.50,
        output_price_per_million=10.00,
        rpm_limit=100,
        tpm_limit=150000,
    ),
    "fake-fast": ModelCapability(
        model_id="fake-fast",
        context_window=32768,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.0,
        output_price_per_million=0.0,
        rpm_limit=1000,
        tpm_limit=1000000,
    ),
    "fake-strong": ModelCapability(
        model_id="fake-strong",
        context_window=32768,
        supports_tools=True,
        supports_json_mode=True,
        supports_streaming=True,
        input_price_per_million=0.0,
        output_price_per_million=0.0,
        rpm_limit=1000,
        tpm_limit=1000000,
    ),
}

EMBEDDING_DIMENSIONS_BY_MODEL: dict[str, int] = {
    "local-code-384": 384,
    "fake-hash-1536": 1536,
    "text-embedding-3-small": 1536,
    "text-embedding-3-large": 3072,
    "text-embedding-004": 768,
    "mistral-embed": 1024,
    "nomic-embed-text": 768,
    "BAAI/bge-large-en-v1.5": 1024,
    "voyage-code-3": 1024,
}


def resolve_model_capability(
    model_id: str,
    overrides: dict[str, dict[str, Any]] | None = None,
) -> ModelCapability:
    """Resolve effective capability metadata for model_id with optional org/project overrides."""
    base = DEFAULT_MODEL_CAPABILITIES.get(model_id)
    if base is None:
        lower = model_id.lower()
        if "haiku" in lower or "mini" in lower or "flash" in lower or "8b" in lower:
            base = ModelCapability(
                model_id=model_id,
                context_window=32768,
                supports_tools=True,
                supports_json_mode=True,
                supports_streaming=True,
                input_price_per_million=0.20,
                output_price_per_million=0.80,
                rpm_limit=30,
                tpm_limit=20000,
            )
        elif ":free" in lower or "free" in lower or "ollama" in lower:
            base = ModelCapability(
                model_id=model_id,
                context_window=32768,
                supports_tools=False,
                supports_json_mode=False,
                supports_streaming=True,
                input_price_per_million=0.0,
                output_price_per_million=0.0,
                rpm_limit=20,
                tpm_limit=12000,
            )
        else:
            base = ModelCapability(
                model_id=model_id,
                context_window=32768,
                supports_tools=True,
                supports_json_mode=True,
                supports_streaming=True,
                input_price_per_million=1.00,
                output_price_per_million=3.00,
                rpm_limit=60,
                tpm_limit=60000,
            )

    if overrides and model_id in overrides and isinstance(overrides[model_id], dict):
        custom = overrides[model_id]
        return ModelCapability(
            model_id=model_id,
            context_window=int(custom.get("context_window", base.context_window)),
            supports_tools=bool(custom.get("supports_tools", base.supports_tools)),
            supports_json_mode=bool(custom.get("supports_json_mode", base.supports_json_mode)),
            supports_streaming=bool(custom.get("supports_streaming", base.supports_streaming)),
            input_price_per_million=float(
                custom.get("input_price_per_million", base.input_price_per_million)
            ),
            output_price_per_million=float(
                custom.get("output_price_per_million", base.output_price_per_million)
            ),
            rpm_limit=int(custom.get("rpm_limit", base.rpm_limit)),
            tpm_limit=int(custom.get("tpm_limit", base.tpm_limit)),
        )
    return base


def resolve_embedding_dimensions(model_name: str, fallback: int = 384) -> int:
    """Return known output vector dimension for an embedding model."""
    return EMBEDDING_DIMENSIONS_BY_MODEL.get(model_name, fallback)


def mask_api_key_last4(raw_key: str | None) -> str | None:
    """Return only the last 4 characters for display so full keys are never returned."""
    if not raw_key:
        return None
    cleaned = raw_key.strip()
    if not cleaned:
        return None
    if len(cleaned) <= 4:
        return cleaned
    return cleaned[-4:]
