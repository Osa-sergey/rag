"""Демонстрация: что в workflow вызывает non-determinism error и чем это заменить.

Запуск: ``python -m pytest temporal_guide/part3_workflows_activities/examples/determinism_violations.py -v``
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from temporalio import activity, workflow
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker


# ----- Активити для get-current-time через Temporal-friendly путь -----
@activity.defn
async def fetch_now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


# ----- Правильный workflow -----
@workflow.defn
class DeterministicWorkflow:
    @workflow.run
    async def run(self) -> dict[str, str | int]:
        # 1. Случайные числа — через workflow.random() (seed из истории).
        rnd = workflow.random().randint(0, 1_000)

        # 2. UUID — через workflow.uuid4().
        request_id = str(workflow.uuid4())

        # 3. Текущее время — через workflow.now() (детерминируется replay'ем).
        wf_now = workflow.now().isoformat()

        # 4. Если нужен «настоящий» wall-clock — через activity.
        real_now = await workflow.execute_activity(
            fetch_now_iso,
            start_to_close_timeout=timedelta(seconds=5),
        )

        return {"rnd": rnd, "request_id": request_id, "wf_now": wf_now, "real_now": real_now}


# ----- Анти-пример: что НЕ надо писать -----
# @workflow.defn
# class BadWorkflow:
#     @workflow.run
#     async def run(self) -> int:
#         import random
#         import time
#         from datetime import datetime
#
#         # Все три вызова — non-determinism. Sandbox не даст импортировать.
#         time.sleep(1)            # ← блокирует worker
#         x = random.randint(0, 9)  # ← разные значения при replay
#         t = datetime.now()        # ← разные значения при replay
#         return x


@pytest.mark.asyncio
async def test_deterministic_workflow_runs() -> None:
    async with await WorkflowEnvironment.start_local() as env:
        async with Worker(
            env.client,
            task_queue="determinism-tq",
            workflows=[DeterministicWorkflow],
            activities=[fetch_now_iso],
        ):
            result = await env.client.execute_workflow(
                DeterministicWorkflow.run,
                id="determinism-demo",
                task_queue="determinism-tq",
            )
            assert "rnd" in result and "request_id" in result
            assert "wf_now" in result and "real_now" in result
