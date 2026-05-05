"""Bulkhead через раздельные task queues.

Сценарий: workflow вызывает «платёжную» activity и «email-овую» activity
на разных task queues. Это позволяет отдельно скейлить worker'ов
и изолировать разные latency profiles.

Запуск: ``python -m pytest temporal_guide/part4_reliability_patterns/examples/bulkhead_task_queues.py -v``
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import timedelta

import pytest
from temporalio import activity, workflow
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker


PAYMENTS_QUEUE = "payments-tq"
EMAILS_QUEUE = "emails-tq"
ORCH_QUEUE = "orchestrator-tq"


@dataclass
class OrderInput:
    order_id: str
    amount: int
    email: str


@activity.defn
async def charge_payment(order: OrderInput) -> str:
    await asyncio.sleep(0.05)
    return f"charge-{order.order_id}"


@activity.defn
async def send_email(to: str, body: str) -> bool:
    await asyncio.sleep(0.05)
    return True


@workflow.defn
class BulkheadOrderWorkflow:
    @workflow.run
    async def run(self, order: OrderInput) -> dict[str, str | bool]:
        # 1. Платёж — в "тяжёлый" pool с маленькой конкурентностью.
        charge_id = await workflow.execute_activity(
            charge_payment, order,
            task_queue=PAYMENTS_QUEUE,
            start_to_close_timeout=timedelta(seconds=5),
        )

        # 2. Письмо — в отдельный pool со своими лимитами.
        sent = await workflow.execute_activity(
            send_email,
            args=[order.email, f"Receipt for {order.order_id}"],
            task_queue=EMAILS_QUEUE,
            start_to_close_timeout=timedelta(seconds=5),
        )

        return {"charge_id": charge_id, "email_sent": sent}


@pytest.mark.asyncio
async def test_bulkhead_workflow_uses_two_queues() -> None:
    async with await WorkflowEnvironment.start_local() as env:
        # Каждый worker «защищает» свой класс операций.
        worker_orchestrator = Worker(
            env.client,
            task_queue=ORCH_QUEUE,
            workflows=[BulkheadOrderWorkflow],
        )
        worker_payments = Worker(
            env.client,
            task_queue=PAYMENTS_QUEUE,
            activities=[charge_payment],
            max_concurrent_activities=4,  # bulkhead: маленький лимит
        )
        worker_emails = Worker(
            env.client,
            task_queue=EMAILS_QUEUE,
            activities=[send_email],
            max_concurrent_activities=64,  # большой пул для лёгких операций
        )

        async with worker_orchestrator, worker_payments, worker_emails:
            result = await env.client.execute_workflow(
                BulkheadOrderWorkflow.run,
                OrderInput(order_id="42", amount=1000, email="user@example.com"),
                id="bulkhead-1",
                task_queue=ORCH_QUEUE,
            )

    assert result["charge_id"] == "charge-42"
    assert result["email_sent"] is True
