"""Replayer: проверка совместимости новой версии workflow с историей старых.

Сценарий для CI:
1. Запустили workflow → получили event history.
2. Изменили код → перед деплоем прокручиваем history через Replayer.
3. Если код стал недетерминированным относительно history — Replayer
   бросит ошибку, и CI блокирует деплой.

Запуск: ``python -m pytest temporal_guide/part6_advanced/examples/replayer_check.py -v``
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from temporalio import activity, workflow
from temporalio.client import WorkflowHistory
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Replayer, Worker


@activity.defn
async def echo(payload: str) -> str:
    return payload


@workflow.defn
class StableWorkflow:
    @workflow.run
    async def run(self, payload: str) -> str:
        return await workflow.execute_activity(
            echo, payload,
            start_to_close_timeout=timedelta(seconds=5),
        )


@pytest.mark.asyncio
async def test_replayer_accepts_compatible_workflow() -> None:
    async with await WorkflowEnvironment.start_local() as env:
        async with Worker(
            env.client,
            task_queue="replay-tq",
            workflows=[StableWorkflow],
            activities=[echo],
        ):
            handle = await env.client.start_workflow(
                StableWorkflow.run, "ping",
                id="replay-1", task_queue="replay-tq",
            )
            assert await handle.result() == "ping"

            # Достаём историю того же workflow.
            history = await handle.fetch_history()

            # Прокручиваем её через Replayer на «новом» коде (он же).
            replayer = Replayer(workflows=[StableWorkflow])
            await replayer.replay_workflow(WorkflowHistory(handle.id, history.events))

            # Если бы код стал недетерминированным, replay_workflow бросил бы исключение.
