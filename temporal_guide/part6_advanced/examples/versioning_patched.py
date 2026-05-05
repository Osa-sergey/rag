"""workflow.patched(): безопасное ветвление между v1 и v2 логикой.

Ситуация: «старые» workflow, начатые до деплоя v2, должны продолжать работу
по v1-веткам. «Новые» workflow видят `patched("v2-validation") == True`
и идут по v2-ветке.

Запуск: ``python -m pytest temporal_guide/part6_advanced/examples/versioning_patched.py -v``
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from temporalio import activity, workflow
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker


@activity.defn
async def v1_validate(payload: str) -> str:
    return f"v1:{payload}"


@activity.defn
async def v2_validate(payload: str) -> str:
    return f"v2:{payload}"


@workflow.defn
class PatchedWorkflow:
    @workflow.run
    async def run(self, payload: str) -> str:
        if workflow.patched("v2-validation"):
            return await workflow.execute_activity(
                v2_validate, payload,
                start_to_close_timeout=timedelta(seconds=5),
            )
        return await workflow.execute_activity(
            v1_validate, payload,
            start_to_close_timeout=timedelta(seconds=5),
        )


@pytest.mark.asyncio
async def test_patched_picks_v2_for_new_workflows() -> None:
    async with await WorkflowEnvironment.start_local() as env:
        async with Worker(
            env.client,
            task_queue="patch-tq",
            workflows=[PatchedWorkflow],
            activities=[v1_validate, v2_validate],
        ):
            result = await env.client.execute_workflow(
                PatchedWorkflow.run, "hello",
                id="patch-1", task_queue="patch-tq",
            )
            assert result == "v2:hello"


# В реальном проекте после того, как все старые workflow завершились,
# заменяем `workflow.patched("v2-validation")` на:
#
#     workflow.deprecate_patch("v2-validation")
#     # ... только v2-ветка ...
#
# А в следующем релизе вообще убираем `patched`/`deprecate_patch` — оставляем
# только v2-логику.
