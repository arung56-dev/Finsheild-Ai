import logging
import threading
import time
from abc import ABC, abstractmethod
from collections import defaultdict

from app.config import get_settings

logger = logging.getLogger(__name__)


class RateLimiter(ABC):
    """Interface for authentication rate limiters (in-memory or Redis-backed)."""

    @abstractmethod
    def is_blocked(self, key: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def record_failure(self, key: str) -> int:
        raise NotImplementedError

    @abstractmethod
    def reset(self, key: str) -> None:
        raise NotImplementedError


class InMemoryLoginRateLimiter(RateLimiter):
    """Sliding-window in-memory rate limiter keyed by username+IP."""

    def __init__(self, max_attempts: int = 5, window_seconds: int = 900):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> list[float]:
        cutoff = now - self.window_seconds
        recent = [ts for ts in self._attempts[key] if ts > cutoff]
        if recent:
            self._attempts[key] = recent
        else:
            self._attempts.pop(key, None)
        return recent

    def is_blocked(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            recent = self._prune(key, now)
            return len(recent) >= self.max_attempts

    def record_failure(self, key: str) -> int:
        now = time.monotonic()
        with self._lock:
            recent = self._prune(key, now)
            recent.append(now)
            self._attempts[key] = recent
            return len(recent)

    def reset(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)


def build_login_rate_limiter() -> RateLimiter:
    """
    Factory returning the configured login rate limiter.
    In-memory sliding window is the dev/single-worker default (`RATE_LIMIT_BACKEND=memory`).
    Multi-worker production deployments should set `RATE_LIMIT_BACKEND=redis` and `REDIS_URL`
    with a Redis-backed `RateLimiter` subclass (e.g., ZSET sliding window / INCR+EXPIRE).
    """
    settings = get_settings()
    backend = (settings.rate_limit_backend or "memory").strip().lower()
    if backend == "redis":
        logger.warning(
            "RATE_LIMIT_BACKEND=redis configured (REDIS_URL=%s); plug in RedisRateLimiter implementation here. Falling back to InMemoryLoginRateLimiter.",
            "set" if settings.redis_url else "unset",
        )
    return InMemoryLoginRateLimiter(max_attempts=5, window_seconds=900)


login_rate_limiter: RateLimiter = build_login_rate_limiter()
