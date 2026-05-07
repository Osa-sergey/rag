"""
Example 01 — Workflows & Activities: основы Temporal.

Демонстрирует:
  - @workflow.defn / @workflow.run — определение workflow
  - @activity.defn — определение activity
  - workflow.execute_activity() — вызов с retry и timeout
  - Typed inputs/outputs через dataclasses
  - RetryPolicy — настройка повторных попыток

Сценарий: Order Processing Pipeline
  validate_order → charge_payment → ship_order → send_notification

Ключевая идея Temporal:
  Workflow — это *durable function*. Если процесс упадёт посреди выполнения,
  Temporal восстановит состояние и продолжит с того же места.
  Activity — единица работы с side effects (IO, API calls, DB).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from enum import Enum

from temporalio import activity, workflow
from temporalio.common import RetryPolicy


# =========================================================================
# Data Models (typed inputs/outputs)
# =========================================================================

class OrderStatus(Enum):
    PENDING = "pending"
    VALIDATED = "validated"
    CHARGED = "charged"
    SHIPPED = "shipped"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class OrderInput:
    """Вход workflow — описание заказа."""
    order_id: str
    customer_email: str
    items: list[str]
    total_amount: float


@dataclass
class OrderResult:
    """Результат workflow."""
    order_id: str
    status: OrderStatus
    tracking_number: str | None = None
    error: str | None = None


@dataclass
class PaymentResult:
    """Результат оплаты."""
    transaction_id: str
    success: bool
    error: str | None = None


@dataclass
class ShipmentResult:
    """Результат отправки."""
    tracking_number: str
    carrier: str


# =========================================================================
# Activities: единицы работы с side effects
# =========================================================================

@activity.defn
async def validate_order(order: OrderInput) -> bool:
    """
    Валидация заказа (проверка наличия товаров, лимитов и т.д.).
    В реальности — запрос к Product Service / Inventory.
    """
    activity.logger.info(f"Validating order {order.order_id}")

    # Mock логика
    if order.total_amount <= 0:
        raise ValueError(f"Invalid amount: {order.total_amount}")
    if not order.items:
        raise ValueError("Order has no items")

    return True


@activity.defn
async def charge_payment(order: OrderInput) -> PaymentResult:
    """
    Списание средств.
    В реальности — запрос к Payment Gateway (Stripe, etc.).
    """
    activity.logger.info(
        f"Charging {order.total_amount} for order {order.order_id}"
    )

    # Mock: транзакция успешна
    return PaymentResult(
        transaction_id=f"txn-{order.order_id}-001",
        success=True,
    )


@activity.defn
async def ship_order(order: OrderInput) -> ShipmentResult:
    """
    Отправка заказа.
    В реальности — запрос к Shipping Service (DHL, FedEx, etc.).
    """
    activity.logger.info(f"Shipping order {order.order_id}")

    return ShipmentResult(
        tracking_number=f"TRACK-{order.order_id}",
        carrier="MockExpress",
    )


@activity.defn
async def send_notification(email: str, message: str) -> bool:
    """Отправка уведомления клиенту."""
    activity.logger.info(f"Sending notification to {email}: {message}")
    return True


# =========================================================================
# Workflow: durable function
# =========================================================================

@workflow.defn
class OrderProcessingWorkflow:
    """
    Order Processing Pipeline.

    Шаги:
      1. validate_order — проверяем данные
      2. charge_payment — списываем деньги
      3. ship_order — отправляем
      4. send_notification — уведомляем клиента

    Если любой шаг падает — Temporal автоматически retry по RetryPolicy.
    Если процесс перезапустится — Temporal продолжит с последнего шага.
    """

    @workflow.run
    async def run(self, order: OrderInput) -> OrderResult:
        # Общая retry policy для всех activity
        retry_policy = RetryPolicy(
            initial_interval=timedelta(seconds=1),
            backoff_coefficient=2.0,
            maximum_attempts=3,
        )

        # Step 1: Validate
        is_valid = await workflow.execute_activity(
            validate_order,
            order,
            start_to_close_timeout=timedelta(seconds=10),
            retry_policy=retry_policy,
        )

        if not is_valid:
            return OrderResult(
                order_id=order.order_id,
                status=OrderStatus.FAILED,
                error="Validation failed",
            )

        # Step 2: Charge payment
        payment = await workflow.execute_activity(
            charge_payment,
            order,
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=retry_policy,
        )

        if not payment.success:
            return OrderResult(
                order_id=order.order_id,
                status=OrderStatus.FAILED,
                error=f"Payment failed: {payment.error}",
            )

        # Step 3: Ship
        shipment = await workflow.execute_activity(
            ship_order,
            order,
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=retry_policy,
        )

        # Step 4: Notify
        await workflow.execute_activity(
            send_notification,
            args=[
                order.customer_email,
                f"Order {order.order_id} shipped! Track: {shipment.tracking_number}",
            ],
            start_to_close_timeout=timedelta(seconds=10),
            retry_policy=retry_policy,
        )

        return OrderResult(
            order_id=order.order_id,
            status=OrderStatus.COMPLETED,
            tracking_number=shipment.tracking_number,
        )
