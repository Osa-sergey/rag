"""
Тесты для Example 06: Timers & Schedules.

Использует time-skipping WorkflowEnvironment для ускорения durable timers.
"""

import asyncio

import pytest

from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from temporal_examples.ex06_timers_schedules.definitions import (
    SubscriptionWorkflow,
    SubscriptionInput,
    SubscriptionStatus,
    send_trial_started,
    send_trial_ending_reminder,
    charge_subscription,
    send_payment_receipt,
    send_cancellation_confirmation,
)


TASK_QUEUE = "test-subscription"
ALL_ACTIVITIES = [
    send_trial_started,
    send_trial_ending_reminder,
    charge_subscription,
    send_payment_receipt,
    send_cancellation_confirmation,
]


class TestSubscriptionWorkflow:
    """Тесты subscription lifecycle с time-skipping."""

    @pytest.mark.asyncio
    async def test_full_lifecycle(self):
        """Полный цикл: trial → billing → expiry (max cycles)."""
        async with await WorkflowEnvironment.start_time_skipping() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[SubscriptionWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                result = await env.client.execute_workflow(
                    SubscriptionWorkflow.run,
                    SubscriptionInput(
                        user_id="USER-001",
                        plan="basic",
                        trial_days=1,
                        billing_cycle_days=1,
                        max_billing_cycles=2,
                    ),
                    id="test-sub-lifecycle",
                    task_queue=TASK_QUEUE,
                )

                assert result.final_status == SubscriptionStatus.EXPIRED.value
                assert result.billing_cycles_completed == 2
                assert result.total_charged > 0

    @pytest.mark.asyncio
    async def test_cancellation_during_trial(self):
        """Отмена во время trial через signal."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[SubscriptionWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                handle = await env.client.start_workflow(
                    SubscriptionWorkflow.run,
                    SubscriptionInput(
                        user_id="USER-002",
                        plan="premium",
                        trial_days=7,
                        billing_cycle_days=30,
                        max_billing_cycles=12,
                    ),
                    id="test-sub-cancel-trial",
                    task_queue=TASK_QUEUE,
                )

                await asyncio.sleep(0.5)
                await handle.signal(
                    SubscriptionWorkflow.cancel_subscription,
                    "Changed my mind",
                )

                result = await handle.result()

                assert result.final_status == SubscriptionStatus.CANCELLED.value
                assert result.total_charged == 0.0

    @pytest.mark.asyncio
    async def test_cancellation_after_billing(self):
        """Отмена после нескольких биллинг-циклов."""
        async with await WorkflowEnvironment.start_time_skipping() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[SubscriptionWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                handle = await env.client.start_workflow(
                    SubscriptionWorkflow.run,
                    SubscriptionInput(
                        user_id="USER-003",
                        plan="premium",
                        trial_days=1,
                        billing_cycle_days=1,
                        max_billing_cycles=12,
                    ),
                    id="test-sub-cancel-billing",
                    task_queue=TASK_QUEUE,
                )

                # Time-skipping will auto-advance timers
                # Wait a bit then cancel
                await asyncio.sleep(3)

                await handle.signal(
                    SubscriptionWorkflow.cancel_subscription,
                    "Too expensive",
                )

                result = await handle.result()

                assert result.final_status == SubscriptionStatus.CANCELLED.value
                assert result.billing_cycles_completed >= 1
                assert result.total_charged > 0

    @pytest.mark.asyncio
    async def test_query_status(self):
        """Query текущего статуса подписки."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[SubscriptionWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                handle = await env.client.start_workflow(
                    SubscriptionWorkflow.run,
                    SubscriptionInput(
                        user_id="USER-004",
                        plan="basic",
                        trial_days=7,
                        billing_cycle_days=30,
                        max_billing_cycles=12,
                    ),
                    id="test-sub-query",
                    task_queue=TASK_QUEUE,
                )

                await asyncio.sleep(0.5)
                status = await handle.query(SubscriptionWorkflow.get_status)
                assert status == "trial"

                # Cancel to finish
                await handle.signal(
                    SubscriptionWorkflow.cancel_subscription, ""
                )
                await handle.result()
