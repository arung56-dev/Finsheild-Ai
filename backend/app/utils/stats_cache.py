import threading
import time
from typing import Any, Callable, TypeVar

T = TypeVar("T")

_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, Any, Any]] = {}
DEFAULT_TTL_SECONDS = 5.0


def get_or_compute_tx_stats(
    key: str,
    watermark: Any,
    compute_fn: Callable[[], T],
    ttl_seconds: float = DEFAULT_TTL_SECONDS,
) -> T:
    """Thread-safe short-TTL + watermark cache for expensive 200k-row SQL aggregate blocks."""
    now = time.monotonic()
    with _LOCK:
        entry = _CACHE.get(key)
        if entry is not None:
            expires_at, prev_watermark, value = entry
            if now < expires_at and prev_watermark == watermark:
                return value

    value = compute_fn()
    with _LOCK:
        _CACHE[key] = (now + ttl_seconds, watermark, value)
    return value


def invalidate_tx_stats_cache() -> None:
    """Clear cached aggregate metrics whenever transactions or accounts are modified."""
    with _LOCK:
        _CACHE.clear()
