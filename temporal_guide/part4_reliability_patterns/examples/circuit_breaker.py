"""Circuit breaker — мини-реализация без внешних зависимостей + интеграция с activity.

Зависимости:
- Один экземпляр breaker'а живёт в процессе worker (per-process state).
- Activity оборачивает реальный downstream-вызов в breaker.
- Когда breaker open, activity бросает ApplicationError("UpstreamUnavailable"),
  Temporal ретраит позже с backoff (см. RetryPolicy).

Запуск: ``python -m pytest temporal_guide/part4_reliability_patterns/examples/circuit_breaker.py -v``
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Awaitable, Callable, TypeVar

import pytest
from temporalio import activity, workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

T = TypeVar("T")


class CircuitOpen(Exception):
    """Breaker сейчас в состоянии OPEN — fail-fast."""


@dataclass
class CircuitBreaker:
    """Простейший трёх-стейтовый breaker."""

    fail_max: int = 3
    reset_timeout: float = 1.0  # секунды

    state: str = "closed"        # closed | open | half_open
    failure_count: int = 0
    opened_at: float = field(default=0.0)

    async def call(self, fn: Callable[..., Awaitable[T]], *args, **kwargs) -> T:
        if self.state == "open":
            if time.monotonic() - self.opened_at >= self.reset_timeout:
                self.state = "half_open"
            else:
                raise CircuitOpen("breaker is open")

        try:
            result = await fn(*args, **kwargs)
        except Exception:
            self._on_failure()
            raise
        self._on_success()
        return result

    def _on_failure(self) -> None:
        if self.state == "half_open":
            self._open()
            return
        self.failure_count += 1
        if self.failure_count >= self.fail_max:
            self._open()

    def _on_success(self) -> None:
        self.failure_count = 0
        self.state = "closed"

    def _open(self) -> None:
        self.state = "open"
        self.opened_at = time.monotonic()


# ----- Activity, использующая breaker -----
_breaker = CircuitBreaker(fail_max=3, reset_timeout=0.05)
_attempts = {"n": 0}


async def _flaky_downstream() -> str:
    """Изображает «больной» внешний сервис: первые 4 вызова падают, затем восстанавливается."""
    _attempts["n"] += 1
    if _attempts["n"] <= 4:
        raise RuntimeError(f"downstream still unhealthy ({_attempts['n']})")
    return "downstream-ok"


@activity.defn
async def call_with_breaker() -> str:
    try:
        return await _breaker.call(_flaky_downstream)
    except CircuitOpen as exc:
        # Конвертим в retryable-ошибку: Temporal отретраит позже.
        raise ApplicationError("Upstream unavailable", type="UpstreamUnavailable") from exc


@workflow.defn
class CircuitBreakerWorkflow:
    @workflow.run
    async def run(self) -> str:
        return await workflow.execute_activity(
            call_with_breaker,
            start_to_close_timeout=timedelta(seconds=5),
            retry_policy=RetryPolicy(
                initial_interval=timedelta(milliseconds=200),
                maximum_interval=timedelta(milliseconds=500),
                backoff_coefficient=1.5,
                maximum_attempts=20,
            ),
        )


@pytest.mark.asyncio
async def test_breaker_recovers_after_open() -> None:
    _attempts["n"] = 0
    _breaker.state = "closed"
    _breaker.failure_count = 0

    async with await WorkflowEnvironment.start_local() as env:
        async with Worker(
            env.client,
            task_queue="cb-tq",
            workflows=[CircuitBreakerWorkflow],
            activities=[call_with_breaker],
        ):
            result = await env.client.execute_workflow(
                CircuitBreakerWorkflow.run, id="cb-1", task_queue="cb-tq",
            )
            assert result == "downstream-ok"
            # Несколько attempts прошли через breaker и retry-policy Temporal'а.
            assert _attempts["n"] >= 5


def test_breaker_state_transitions_in_isolation() -> None:
    """Юнит-тест самого breaker'а — без Temporal."""

    async def main() -> None:
        cb = CircuitBreaker(fail_max=2, reset_timeout=0.01)

        async def boom() -> None:
            raise RuntimeError("boom")

        with pytest.raises(RuntimeError):
            await cb.call(boom)
        assert cb.state == "closed"

        with pytest.raises(RuntimeError):
            await cb.call(boom)
        assert cb.state == "open"

        # Сразу — fail-fast.
        with pytest.raises(CircuitOpen):
            await cb.call(boom)

        await asyncio.sleep(0.02)  # ждём reset_timeout

        async def ok() -> str:
            return "ok"

        # half_open → success → closed
        result = await cb.call(ok)
        assert result == "ok"
        assert cb.state == "closed"

    asyncio.run(main())
