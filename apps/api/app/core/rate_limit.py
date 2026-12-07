"""Rate limiting per user, IP, and project for expensive and auth endpoints."""

import time
from collections import defaultdict, deque
from threading import Lock

from redis.asyncio import Redis

from app.core.exceptions import AppError
from app.core.logging import get_logger

logger = get_logger(__name__)


class RateLimitExceededError(AppError):
    """Raised when a caller exceeds the configured request budget."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(
            status_code=429,
            title="Rate Limit Exceeded",
            detail=f"Too many requests. Retry after {retry_after_seconds} seconds.",
            error_type="https://sourcewise.dev/problems/rate-limited",
            headers={"Retry-After": str(retry_after_seconds)},
        )


class RateLimiter:
    """Sliding-window rate limiter backed by Redis with an in-memory fallback."""

    def __init__(self, redis_client: Redis | None = None) -> None:
        self._redis = redis_client
        self._local_windows: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    async def check(self, key: str, limit: int, window_seconds: int) -> None:
        """Verify and record a hit against key; raise RateLimitExceededError if over limit."""
        if self._redis is not None:
            try:
                now_ms = int(time.time() * 1000)
                cutoff_ms = now_ms - (window_seconds * 1000)
                redis_key = f"rl:{key}"
                pipe = self._redis.pipeline()
                pipe.zremrangebyscore(redis_key, 0, cutoff_ms)
                pipe.zadd(redis_key, {f"{now_ms}-{id(pipe)}": now_ms})
                pipe.zcard(redis_key)
                pipe.expire(redis_key, window_seconds)
                results = await pipe.execute()
                count = int(results[2])
                if count > limit:
                    raise RateLimitExceededError(retry_after_seconds=window_seconds)
                return
            except RateLimitExceededError:
                raise
            except Exception as exc:
                # Fall back to in-process window if Redis is transiently unreachable
                logger.warning("redis_rate_limit_fallback", error=str(exc))

        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._local_windows[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])))
                raise RateLimitExceededError(retry_after_seconds=retry_after)
            bucket.append(now)
