"""Fan-out/fan-in, ограничение конкурентности (Semaphore), first-completed.

Запуск: ``python -m pytest temporal_guide/part3_workflows_activities/examples/parallel_activities.py -v``
"""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from temporalio import activity, workflow
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker


@activity.defn
async def slow_double(x: int) -> int:
    await asyncio.sleep(0.05)
    return x * 2


@activity.defn
async def fast_path(label: str) -> str:
    await asyncio.sleep(0.05)
    return f"fast-{label}"


@activity.defn
async def slow_path(label: str) -> str:
    await asyncio.sleep(0.5)
    return f"slow-{label}"


@workflow.defn
class FanOutWorkflow:
    @workflow.run
    async def run(self, items: list[int]) -> list[int]:
        futures = [
            workflow.execute_activity(
                slow_double, x,
                start_to_close_timeout=timedelta(seconds=5),
            )
            for x in items
        ]
        return await asyncio.gather(*futures)


@workflow.defn
class BoundedFanOutWorkflow:
    @workflow.run
    async def run(self, items: list[int], limit: int) -> list[int]:
        sem = asyncio.Semaphore(limit)

        async def with_limit(value: int) -> int:
            async with sem:
                return await workflow.execute_activity(
                    slow_double, value,
                    start_to_close_timeout=timedelta(seconds=5),
                )

        return await asyncio.gather(*(with_limit(v) for v in items))


@workflow.defn
class FirstCompletedWorkflow:
    """Получаем результат от того DC, кто ответит первым; остальное отменяем."""

    @workflow.run
    async def run(self) -> str:
        tasks = [
            asyncio.create_task(
                workflow.execute_activity(
                    fast_path, "dc1",
                    start_to_close_timeout=timedelta(seconds=5),
                )
            ),
            asyncio.create_task(
                workflow.execute_activity(
                    slow_path, "dc2",
                    start_to_close_timeout=timedelta(seconds=5),
                )
            ),
        ]
        done, pending = await workflow.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        return done.pop().result()


@pytest.fixture
async def env():
    async with await WorkflowEnvironment.start_local() as env:
        yield env


@pytest.mark.asyncio
async def test_fan_out(env: WorkflowEnvironment) -> None:
    async with Worker(
        env.client,
        task_queue="parallel-tq",
        workflows=[FanOutWorkflow],
        activities=[slow_double],
    ):
        result = await env.client.execute_workflow(
            FanOutWorkflow.run, [1, 2, 3, 4, 5],
            id="fan-out-1", task_queue="parallel-tq",
        )
        assert result == [2, 4, 6, 8, 10]


@pytest.mark.asyncio
async def test_bounded_fan_out(env: WorkflowEnvironment) -> None:
    async with Worker(
        env.client,
        task_queue="parallel-tq",
        workflows=[BoundedFanOutWorkflow],
        activities=[slow_double],
    ):
        result = await env.client.execute_workflow(
            BoundedFanOutWorkflow.run, args=[[1, 2, 3, 4, 5, 6, 7], 2],
            id="bounded-1", task_queue="parallel-tq",
        )
        assert result == [2, 4, 6, 8, 10, 12, 14]


@pytest.mark.asyncio
async def test_first_completed(env: WorkflowEnvironment) -> None:
    async with Worker(
        env.client,
        task_queue="parallel-tq",
        workflows=[FirstCompletedWorkflow],
        activities=[fast_path, slow_path],
    ):
        result = await env.client.execute_workflow(
            FirstCompletedWorkflow.run,
            id="first-completed-1", task_queue="parallel-tq",
        )
        assert result == "fast-dc1"
