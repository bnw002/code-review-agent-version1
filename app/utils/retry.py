import asyncio
import functools
import random
import time
from collections.abc import Callable, Coroutine
from typing import Any, ParamSpec, TypeVar

from app.core.exceptions import ExternalServiceError

P = ParamSpec("P")
T = TypeVar("T")


class CircuitOpenError(ExternalServiceError):
    error_code = "circuit_open"


class CircuitBreaker:
    """Per-dependency circuit breaker (SPEC §20.6): opens after
    `failure_threshold` consecutive failures within `window_s`, short-
    circuits for `open_duration_s`, then allows a half-open probe."""

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        window_s: float = 60.0,
        open_duration_s: float = 30.0,
    ) -> None:
        self._failure_threshold = failure_threshold
        self._window_s = window_s
        self._open_duration_s = open_duration_s
        self._failure_times: list[float] = []
        self._opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        if self._opened_at is None:
            return False
        if time.monotonic() - self._opened_at >= self._open_duration_s:
            # Half-open: let the next call probe the dependency again
            # rather than staying open forever.
            self._opened_at = None
            self._failure_times.clear()
            return False
        return True

    def record_success(self) -> None:
        self._failure_times.clear()
        self._opened_at = None

    def record_failure(self) -> None:
        now = time.monotonic()
        self._failure_times = [
            t for t in self._failure_times if now - t < self._window_s
        ]
        self._failure_times.append(now)
        if len(self._failure_times) >= self._failure_threshold:
            self._opened_at = now


def with_retry(
    *,
    max_attempts: int,
    retryable: tuple[type[Exception], ...],
    backoff_base_s: float = 1.0,
    backoff_factor: float = 2.0,
    circuit_breaker: CircuitBreaker | None = None,
) -> Callable[
    [Callable[P, Coroutine[Any, Any, T]]], Callable[P, Coroutine[Any, Any, T]]
]:
    """Decorator factory: retries `retryable` exceptions with exponential
    backoff + jitter (SPEC §20.4), optionally wired to a shared
    `CircuitBreaker` (SPEC §20.6)."""

    def decorator(
        func: Callable[P, Coroutine[Any, Any, T]],
    ) -> Callable[P, Coroutine[Any, Any, T]]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            if circuit_breaker is not None and circuit_breaker.is_open:
                raise CircuitOpenError(f"circuit breaker open for {func.__name__}")

            last_exc: Exception | None = None
            for attempt in range(max_attempts):
                try:
                    result = await func(*args, **kwargs)
                except retryable as exc:
                    last_exc = exc
                    if circuit_breaker is not None:
                        circuit_breaker.record_failure()
                    if attempt + 1 >= max_attempts:
                        raise
                    delay = backoff_base_s * (backoff_factor**attempt)
                    await asyncio.sleep(delay + random.uniform(0, delay * 0.1))
                else:
                    if circuit_breaker is not None:
                        circuit_breaker.record_success()
                    return result

            # Unreachable given the raise above on the final attempt, but
            # keeps mypy --strict happy about every path returning/raising.
            assert last_exc is not None
            raise last_exc

        return wrapper

    return decorator
