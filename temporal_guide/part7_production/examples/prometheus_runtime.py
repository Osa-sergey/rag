"""Prometheus + Temporal: настройка Runtime, перечень ключевых метрик.

Запуск worker'а с этим runtime:

    python -m temporal_guide.part7_production.examples.prometheus_runtime

После запуска метрики будут доступны на http://localhost:9000/metrics.
"""
from __future__ import annotations

import asyncio

from temporalio.client import Client
from temporalio.runtime import PrometheusConfig, Runtime, TelemetryConfig
from temporalio.worker import Worker

from temporal_guide.part2_temporal_intro.examples.hello.activities import say_hello
from temporal_guide.part2_temporal_intro.examples.hello.workflows import GreetingWorkflow

# Ключевые метрики, на которые стоит навесить алерты:
KEY_METRICS = [
    "temporal_request_latency",
    "temporal_long_request_latency",
    "temporal_workflow_task_execution_failed",
    "temporal_activity_execution_failed",
    "temporal_workflow_task_schedule_to_start_latency",
    "temporal_sticky_cache_hit",
    "temporal_sticky_cache_miss",
]


async def main() -> None:
    runtime = Runtime(
        telemetry=TelemetryConfig(
            metrics=PrometheusConfig(bind_address="0.0.0.0:9000"),
        ),
    )
    client = await Client.connect("localhost:7233", runtime=runtime)
    worker = Worker(
        client,
        task_queue="metrics-demo-tq",
        workflows=[GreetingWorkflow],
        activities=[say_hello],
    )
    print("worker started; metrics on http://localhost:9000/metrics")
    print("watch for:", ", ".join(KEY_METRICS))
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
