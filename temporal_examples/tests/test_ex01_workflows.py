"""
Тесты для Example 01: Workflows & Activities.

Использует temporalio.testing.WorkflowEnvironment —
полноценный in-memory Temporal server для тестирования.
"""

import pytest

from temporalio.testing import WorkflowEnvironment, ActivityEnvironment
from temporalio.worker import Worker

from temporal_examples.ex01_workflows_basics.definitions import (
    OrderProcessingWorkflow,
    OrderInput,
    OrderStatus,
    validate_order,
    charge_payment,
    ship_order,
    send_notification,
)


TASK_QUEUE = "test-order-queue"
ALL_ACTIVITIES = [validate_order, charge_payment, ship_order, send_notification]


class TestOrderProcessingWorkflow:
    """Тесты order processing pipeline."""

    @pytest.mark.asyncio
    async def test_successful_order(self):
        """Полный успешный цикл: validate → charge → ship → notify."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[OrderProcessingWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                order = OrderInput(
                    order_id="ORD-001",
                    customer_email="test@example.com",
                    items=["laptop", "mouse"],
                    total_amount=1500.0,
                )

                result = await env.client.execute_workflow(
                    OrderProcessingWorkflow.run,
                    order,
                    id="test-order-001",
                    task_queue=TASK_QUEUE,
                )

                assert result.order_id == "ORD-001"
                assert result.status == OrderStatus.COMPLETED.value
                assert result.tracking_number is not None
                assert result.tracking_number.startswith("TRACK-")

    @pytest.mark.asyncio
    async def test_empty_order_fails(self):
        """Заказ без товаров должен провалиться на валидации."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[OrderProcessingWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                order = OrderInput(
                    order_id="ORD-002",
                    customer_email="test@example.com",
                    items=[],
                    total_amount=100.0,
                )

                with pytest.raises(Exception):
                    await env.client.execute_workflow(
                        OrderProcessingWorkflow.run,
                        order,
                        id="test-order-002",
                        task_queue=TASK_QUEUE,
                    )


class TestActivitiesDirectly:
    """Прямое тестирование activity (без workflow)."""

    @pytest.mark.asyncio
    async def test_validate_order_success(self):
        env = ActivityEnvironment()
        order = OrderInput(
            order_id="test",
            customer_email="a@b.com",
            items=["item1"],
            total_amount=100.0,
        )
        result = await env.run(validate_order, order)
        assert result is True

    @pytest.mark.asyncio
    async def test_validate_order_invalid_amount(self):
        env = ActivityEnvironment()
        order = OrderInput(
            order_id="test",
            customer_email="a@b.com",
            items=["item1"],
            total_amount=-10.0,
        )
        with pytest.raises(ValueError, match="Invalid amount"):
            await env.run(validate_order, order)

    @pytest.mark.asyncio
    async def test_charge_payment(self):
        env = ActivityEnvironment()
        order = OrderInput(
            order_id="test",
            customer_email="a@b.com",
            items=["item1"],
            total_amount=100.0,
        )
        result = await env.run(charge_payment, order)
        assert result.success is True
        assert result.transaction_id.startswith("txn-")

    @pytest.mark.asyncio
    async def test_ship_order(self):
        env = ActivityEnvironment()
        order = OrderInput(
            order_id="ORD-003",
            customer_email="a@b.com",
            items=["item1"],
            total_amount=100.0,
        )
        result = await env.run(ship_order, order)
        assert result.tracking_number == "TRACK-ORD-003"
        assert result.carrier == "MockExpress"
