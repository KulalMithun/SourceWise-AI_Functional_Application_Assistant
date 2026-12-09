"""Shared Redis token bucket and adaptive backoff for LLM and embedding providers."""

import asyncio
import random
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from redis.asyncio import Redis

from app.core.logging import get_logger

logger = get_logger(__name__)

RateLimitWaitCallback = Callable[[float, str], Awaitable[None]]

_DURATION_PART_RE = re.compile(r"(\d+(?:\.\d+)?)(ms|s|m|h)")

_TOKEN_BUCKET_LUA = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local capacity = tonumber(ARGV[2])
local refill_per_ms = tonumber(ARGV[3])
local requested = tonumber(ARGV[4])

local data = redis.call("HMGET", key, "tokens", "last_ms")
local tokens = tonumber(data[1])
local last_ms = tonumber(data[2])
if tokens == nil or last_ms == nil then
  tokens = capacity
  last_ms = now_ms
else
  local elapsed = math.max(0, now_ms - last_ms)
  tokens = math.min(capacity, tokens + (elapsed * refill_per_ms))
  last_ms = now_ms
end

if tokens >= requested then
  tokens = tokens - requested
  redis.call("HMSET", key, "tokens", tokens, "last_ms", last_ms)
  redis.call("EXPIRE", key, 120)
  return {1, 0}
end

local deficit = requested - tokens
local wait_ms = math.ceil(deficit / math.max(refill_per_ms, 0.000001))
redis.call("HMSET", key, "tokens", tokens, "last_ms", last_ms)
redis.call("EXPIRE", key, 120)
return {0, wait_ms}
"""


def _parse_duration_token(raw: str) -> float | None:
    text = raw.strip().lower()
    if not text:
        return None
    try:
        return max(0.0, float(text))
    except ValueError:
        pass

    matches = _DURATION_PART_RE.findall(text)
    if matches:
        total = 0.0
        for num_str, unit in matches:
            val = float(num_str)
            if unit == "ms":
                total += val / 1000.0
            elif unit == "s":
                total += val
            elif unit == "m":
                total += val * 60.0
            elif unit == "h":
                total += val * 3600.0
        return max(0.0, total)

    try:
        target = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        if target.tzinfo is None:
            target = target.replace(tzinfo=UTC)
        return max(0.0, (target - datetime.now(UTC)).total_seconds())
    except ValueError:
        pass

    try:
        dt = parsedate_to_datetime(raw.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return max(0.0, (dt - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError):
        return None


def parse_rate_limit_wait_seconds(
    headers: Mapping[str, str] | None,
    *,
    attempt: int,
    base_delay: float = 1.0,
    max_delay: float = 45.0,
) -> float:
    """Compute wait duration honoring Retry-After and provider reset headers with jitter."""
    header_wait: float | None = None
    if headers:
        lowered = {k.lower(): v for k, v in headers.items() if v is not None}
        for header_name in (
            "retry-after",
            "x-ratelimit-reset-requests",
            "x-ratelimit-reset-tokens",
            "anthropic-ratelimit-requests-reset",
            "anthropic-ratelimit-tokens-reset",
        ):
            raw = lowered.get(header_name)
            if raw:
                parsed = _parse_duration_token(raw)
                if parsed is not None and parsed > 0:
                    header_wait = parsed if header_wait is None else max(header_wait, parsed)

    if header_wait is not None:
        capped = min(max_delay, header_wait)
    else:
        capped = min(max_delay, base_delay * (2**attempt))
    jitter = random.uniform(0.05, 0.35)  # noqa: S311
    return round(min(max_delay, capped + jitter), 3)


class _InMemoryBucket:
    def __init__(self) -> None:
        self.tokens: float | None = None
        self.last_ms: float = 0.0


class ProviderTokenBucket:
    """Distributed per-provider/model RPM and TPM token bucket backed by Redis."""

    def __init__(self, redis_client: Redis | None = None) -> None:
        self._redis = redis_client
        self._local: dict[str, _InMemoryBucket] = {}
        self._lock = asyncio.Lock()

    async def _try_take(self, key: str, capacity: int, requested: int) -> float:
        now_ms = int(time.time() * 1000)
        cap = max(1, capacity)
        req = min(cap, max(1, requested))
        refill_per_ms = cap / 60000.0

        if self._redis is not None:
            try:
                res = await self._redis.eval(  # type: ignore[misc]
                    _TOKEN_BUCKET_LUA,
                    1,
                    key,
                    str(now_ms),
                    str(cap),
                    f"{refill_per_ms:.8f}",
                    str(req),
                )
                allowed = int(res[0])
                wait_ms = int(res[1])
                return 0.0 if allowed == 1 else max(0.05, wait_ms / 1000.0)
            except Exception as exc:
                logger.warning("llm_redis_bucket_fallback", error=str(exc))

        async with self._lock:
            bucket = self._local.setdefault(key, _InMemoryBucket())
            mono_ms = time.monotonic() * 1000.0
            if bucket.tokens is None:
                bucket.tokens = float(cap)
                bucket.last_ms = mono_ms
            else:
                elapsed = max(0.0, mono_ms - bucket.last_ms)
                bucket.tokens = min(float(cap), bucket.tokens + (elapsed * refill_per_ms))
                bucket.last_ms = mono_ms

            if bucket.tokens >= req:
                bucket.tokens -= req
                return 0.0
            deficit = req - bucket.tokens
            return max(0.05, min(60.0, (deficit / max(refill_per_ms, 1e-6)) / 1000.0))

    async def acquire(
        self,
        *,
        provider: str,
        model: str,
        estimated_tokens: int,
        rpm_limit: int,
        tpm_limit: int,
        on_wait: RateLimitWaitCallback | None = None,
        max_total_wait_seconds: float = 90.0,
    ) -> None:
        """Queue until both RPM and TPM buckets allow one call with estimated_tokens."""
        safe_model = re.sub(r"[^A-Za-z0-9._:-]+", "_", model)
        rpm_key = f"llm:bucket:{provider}:{safe_model}:rpm"
        tpm_key = f"llm:bucket:{provider}:{safe_model}:tpm"
        elapsed_wait = 0.0

        while True:
            rpm_wait = await self._try_take(rpm_key, rpm_limit, 1)
            tpm_wait = await self._try_take(tpm_key, tpm_limit, estimated_tokens)
            wait_sec = max(rpm_wait, tpm_wait)
            if wait_sec <= 0.0:
                return
            if elapsed_wait + wait_sec > max_total_wait_seconds:
                wait_sec = max(0.05, max_total_wait_seconds - elapsed_wait)
                if wait_sec <= 0.0:
                    return
            if on_wait is not None:
                await on_wait(wait_sec, "waiting for provider rate limit")
            await asyncio.sleep(wait_sec)
            elapsed_wait += wait_sec
            if elapsed_wait >= max_total_wait_seconds:
                return
