"""Signal-with-start: один workflow на пользователя, копит события через signal.

Сценарий: на каждое событие пользователя мы делаем ``signal_with_start`` —
если workflow ещё не существует, он создастся; иначе сразу пошлётся signal.
Через 5 событий или таймаут workflow завершается.

Запуск: ``python -m pytest temporal_guide/part5_interactivity_time/examples/aggregator_signal_with_start.py -v``
"""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from temporalio import workflow
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker


@workflow.defn
class UserEventAggregator:
    def __init__(self) -> None:
        self.events: list[str] = []

    @workflow.signal
    def add_event(self, event: str) -> None:
        self.events.append(event)

    @workflow.run
    async def run(self) -> list[str]:
        try:
            await workflow.wait_condition(
                lambda: len(self.events) >= 5,
                timeout=timedelta(seconds=10),
            )
        except asyncio.TimeoutError:
            pass  # тайм-аут: возвращаем то, что накопилось
        return self.events


@pytest.mark.asyncio
async def test_signal_with_start_aggregates_events() -> None:
    async with await WorkflowEnvironment.start_local() as env:
        async with Worker(
            env.client,
            task_queue="agg-tq",
            workflows=[UserEventAggregator],
        ):
            wf_id = "agg-user-42"

            # Первые два события создадут workflow и сразу пошлют signal.
            for ev in ["click", "scroll"]:
                await env.client.start_workflow(
                    UserEventAggregator.run,
                    id=wf_id,
                    task_queue="agg-tq",
                    start_signal="add_event",
                    start_signal_args=[ev],
                )

            # Остальные — попадут в уже живой workflow.
            handle = env.client.get_workflow_handle(wf_id)
            for ev in ["add_to_cart", "purchase", "review"]:
                await handle.signal(UserEventAggregator.add_event, ev)

            result = await handle.result()
            assert result == ["click", "scroll", "add_to_cart", "purchase", "review"]
