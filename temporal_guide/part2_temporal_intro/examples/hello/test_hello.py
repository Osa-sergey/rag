"""Тест hello-workflow без внешнего Temporal-сервера."""
from __future__ import annotations

import uuid

import pytest
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from .activities import say_hello
from .workflows import GreetingWorkflow


@pytest.mark.asyncio
async def test_hello_world() -> None:
    async with await WorkflowEnvironment.start_local() as env:
        async with Worker(
            env.client,
            task_queue="hello-tq",
            workflows=[GreetingWorkflow],
            activities=[say_hello],
        ):
            result = await env.client.execute_workflow(
                GreetingWorkflow.run,
                "World",
                id=f"hello-{uuid.uuid4()}",
                task_queue="hello-tq",
            )
            assert result == "Hello, World!"
