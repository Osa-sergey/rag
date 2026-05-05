"""RetryPolicy: backoff, max_attempts, non_retryable_error_types.

Запуск: ``python -m pytest temporal_guide/part4_reliability_patterns/examples/retry_policy_demo.py -v``
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from temporalio import activity, workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker


# Глобальный счётчик attempts (тестовый трюк — в проде так не делают).
_attempts: dict[str, int] = {"transient": 0, "fatal": 0}


@activity.defn
async def flaky_activity(name: str) -> str:
    """Падает ~3 раза, затем успешно возвращает результат."""
    _attempts[name] += 1
    if _attempts[name] < 3:
        raise RuntimeError(f"transient failure {_attempts[name]}")
    return f"ok-after-{_attempts[name]}-attempts"


@activity.defn
async def fatal_activity(name: str) -> str:
    """Кидает non_retryable — Temporal не должен ретраить."""
    _attempts[name] += 1
    raise ApplicationError("bad input", type="ValidationError", non_retryable=True)


@workflow.defn
class FlakyWorkflow:
    @workflow.run
    async def run(self) -> str:
        return await workflow.execute_activity(
            flaky_activity, "transient",
            start_to_close_timeout=timedelta(seconds=5),
            retry_policy=RetryPolicy(
                initial_interval=timedelta(milliseconds=10),
                maximum_interval=timedelta(milliseconds=100),
                backoff_coefficient=2.0,
                maximum_attempts=10,
            ),
        )


@workflow.defn
class FatalWorkflow:
    @workflow.run
    async def run(self) -> str:
        return await workflow.execute_activity(
            fatal_activity, "fatal",
            start_to_close_timeout=timedelta(seconds=5),
            retry_policy=RetryPolicy(
                initial_interval=timedelta(milliseconds=10),
                maximum_attempts=5,
                non_retryable_error_types=["ValidationError"],
            ),
        )


@pytest.mark.asyncio
async def test_retry_recovers_after_transient_failures() -> None:
    _attempts["transient"] = 0
    async with await WorkflowEnvironment.start_local() as env:
        async with Worker(
            env.client,
            task_queue="retry-tq",
            workflows=[FlakyWorkflow],
            activities=[flaky_activity],
        ):
            result = await env.client.execute_workflow(
                FlakyWorkflow.run, id="flaky-1", task_queue="retry-tq",
            )
            assert result == "ok-after-3-attempts"
            assert _attempts["transient"] == 3


@pytest.mark.asyncio
async def test_non_retryable_stops_after_one_attempt() -> None:
    _attempts["fatal"] = 0
    async with await WorkflowEnvironment.start_local() as env:
        async with Worker(
            env.client,
            task_queue="retry-tq",
            workflows=[FatalWorkflow],
            activities=[fatal_activity],
        ):
            with pytest.raises(Exception) as exc_info:
                await env.client.execute_workflow(
                    FatalWorkflow.run, id="fatal-1", task_queue="retry-tq",
                )
            assert isinstance(exc_info.value.__cause__, (ActivityError, ApplicationError))
            # Был ровно 1 attempt: non_retryable_error_types сработал.
            assert _attempts["fatal"] == 1
