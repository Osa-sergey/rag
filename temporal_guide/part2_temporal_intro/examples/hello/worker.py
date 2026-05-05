"""Worker для hello-workflow.

Перед запуском поднимите Temporal dev-сервер: ``temporal server start-dev``.
Запуск: ``python -m temporal_guide.part2_temporal_intro.examples.hello.worker``
"""
from __future__ import annotations

import asyncio

from temporalio.client import Client
from temporalio.worker import Worker

from .activities import say_hello
from .workflows import GreetingWorkflow

TASK_QUEUE = "hello-task-queue"


async def main() -> None:
    client = await Client.connect("localhost:7233")
    worker = Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[GreetingWorkflow],
        activities=[say_hello],
    )
    print(f"worker started, task_queue={TASK_QUEUE!r}; Ctrl-C to stop")
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
