import pytest

from app.core.exceptions import ExternalServiceError
from app.utils.retry import CircuitBreaker, CircuitOpenError, with_retry


class _FlakyError(ExternalServiceError):
    error_code = "flaky"


async def test_with_retry_retries_up_to_max_attempts_then_raises() -> None:
    attempts = 0

    @with_retry(max_attempts=3, retryable=(_FlakyError,), backoff_base_s=0.0)
    async def always_fails() -> None:
        nonlocal attempts
        attempts += 1
        raise _FlakyError("boom")

    with pytest.raises(_FlakyError):
        await always_fails()
    assert attempts == 3


async def test_with_retry_succeeds_after_transient_failures() -> None:
    attempts = 0

    @with_retry(max_attempts=3, retryable=(_FlakyError,), backoff_base_s=0.0)
    async def fails_twice_then_succeeds() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise _FlakyError("boom")
        return "ok"

    assert await fails_twice_then_succeeds() == "ok"
    assert attempts == 3


async def test_circuit_breaker_opens_after_five_consecutive_failures() -> None:
    breaker = CircuitBreaker(failure_threshold=5, window_s=60.0, open_duration_s=30.0)

    @with_retry(
        max_attempts=1,
        retryable=(_FlakyError,),
        backoff_base_s=0.0,
        circuit_breaker=breaker,
    )
    async def always_fails() -> None:
        raise _FlakyError("boom")

    for _ in range(5):
        with pytest.raises(_FlakyError):
            await always_fails()

    assert breaker.is_open

    with pytest.raises(CircuitOpenError):
        await always_fails()
