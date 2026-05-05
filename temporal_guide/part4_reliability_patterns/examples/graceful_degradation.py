"""Graceful degradation: fallback после retry, feature-flag через signal, defer через child workflow.

Запуск: ``python -m pytest temporal_guide/part4_reliability_patterns/examples/graceful_degradation.py -v``
"""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from temporalio import activity, workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker


# ----- Активити -----
@activity.defn
async def premium_recommendations(user_id: str) -> list[str]:
    raise ApplicationError("recs service down", type="UpstreamUnavailable")


@activity.defn
async def default_recommendations() -> list[str]:
    return ["best-seller-1", "best-seller-2"]


@activity.defn
async def charge_payment(order_id: str) -> str:
    return f"charge-{order_id}"


@activity.defn
async def send_receipt_email(order_id: str) -> bool:
    await asyncio.sleep(0.05)
    return True


# ----- Сценарий 1: fallback после исчерпания retry -----
@workflow.defn
class RecommendationsWorkflow:
    @workflow.run
    async def run(self, user_id: str) -> list[str]:
        try:
            return await workflow.execute_activity(
                premium_recommendations, user_id,
                start_to_close_timeout=timedelta(seconds=2),
                retry_policy=RetryPolicy(
                    initial_interval=timedelta(milliseconds=10),
                    maximum_attempts=2,
                ),
            )
        except ActivityError:
            return await workflow.execute_activity(
                default_recommendations,
                start_to_close_timeout=timedelta(seconds=2),
            )


# ----- Сценарий 2: feature-flag через signal -----
@workflow.defn
class FeatureFlagWorkflow:
    def __init__(self) -> None:
        self.use_premium_path: bool = True

    @workflow.signal
    def disable_premium(self) -> None:
        self.use_premium_path = False

    @workflow.run
    async def run(self, user_id: str) -> list[str]:
        if self.use_premium_path:
            try:
                return await workflow.execute_activity(
                    premium_recommendations, user_id,
                    start_to_close_timeout=timedelta(seconds=2),
                    retry_policy=RetryPolicy(maximum_attempts=1),
                )
            except ActivityError:
                pass
        return await workflow.execute_activity(
            default_recommendations,
            start_to_close_timeout=timedelta(seconds=2),
        )


# ----- Сценарий 3: defer некритичной работы через child workflow -----
@workflow.defn
class SendReceiptWorkflow:
    @workflow.run
    async def run(self, order_id: str) -> bool:
        return await workflow.execute_activity(
            send_receipt_email, order_id,
            start_to_close_timeout=timedelta(seconds=5),
            retry_policy=RetryPolicy(maximum_attempts=10),
        )


@workflow.defn
class DeferOrderWorkflow:
    @workflow.run
    async def run(self, order_id: str) -> str:
        # Критическая часть — синхронно с retry.
        charge_id = await workflow.execute_activity(
            charge_payment, order_id,
            start_to_close_timeout=timedelta(seconds=5),
        )

        # Письмо — fire-and-forget; родитель не ждёт child.
        await workflow.start_child_workflow(
            SendReceiptWorkflow.run, order_id,
            id=f"receipt-{order_id}",
            parent_close_policy=workflow.ParentClosePolicy.ABANDON,
        )
        return charge_id


# ----- Тесты -----
@pytest.mark.asyncio
async def test_fallback_to_default_recs() -> None:
    async with await WorkflowEnvironment.start_local() as env:
        async with Worker(
            env.client,
            task_queue="degrade-tq",
            workflows=[RecommendationsWorkflow],
            activities=[premium_recommendations, default_recommendations],
        ):
            result = await env.client.execute_workflow(
                RecommendationsWorkflow.run, "u1",
                id="recs-1", task_queue="degrade-tq",
            )
            assert result == ["best-seller-1", "best-seller-2"]


@pytest.mark.asyncio
async def test_feature_flag_signal_disables_premium() -> None:
    async with await WorkflowEnvironment.start_local() as env:
        async with Worker(
            env.client,
            task_queue="degrade-tq",
            workflows=[FeatureFlagWorkflow],
            activities=[premium_recommendations, default_recommendations],
        ):
            handle = await env.client.start_workflow(
                FeatureFlagWorkflow.run, "u1",
                id="flag-1", task_queue="degrade-tq",
            )
            await handle.signal(FeatureFlagWorkflow.disable_premium)
            result = await handle.result()
            # Premium отключён сигналом → должны прийти дефолтные.
            assert result == ["best-seller-1", "best-seller-2"]


@pytest.mark.asyncio
async def test_defer_via_child_workflow() -> None:
    async with await WorkflowEnvironment.start_local() as env:
        async with Worker(
            env.client,
            task_queue="degrade-tq",
            workflows=[DeferOrderWorkflow, SendReceiptWorkflow],
            activities=[charge_payment, send_receipt_email],
        ):
            charge_id = await env.client.execute_workflow(
                DeferOrderWorkflow.run, "42",
                id="defer-1", task_queue="degrade-tq",
            )
            assert charge_id == "charge-42"
