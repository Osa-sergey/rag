"""Стартует hello-workflow и печатает результат.

Запуск: ``python -m temporal_guide.part2_temporal_intro.examples.hello.starter``
"""
from __future__ import annotations

import asyncio

from temporalio.client import Client

from .workflows import GreetingWorkflow
from .worker import TASK_QUEUE


async def main() -> None:
    client = await Client.connect("localhost:7233")
    result = await client.execute_workflow(
        GreetingWorkflow.run,
        "World",
        id="greeting-workflow-1",
        task_queue=TASK_QUEUE,
    )
    print(result)


if __name__ == "__main__":
    asyncio.run(main())
