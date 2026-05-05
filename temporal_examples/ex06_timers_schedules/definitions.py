"""
Example 06 — Timers & Scheduled Workflows.

Демонстрирует:
  - workflow.sleep() — durable timer (переживает перезапуски)
  - Signal + timeout pattern — ожидание с дедлайном
  - Side effects через workflow.random() / workflow.now()

Сценарий: Subscription Lifecycle
  1. trial_period (7 дней) — бесплатный период
  2. reminder — уведомление перед окончанием trial
  3. charge — списание за подписку
  4. renewal_cycle — ежемесячное продление
  5. cancellation — отмена через signal

Ключевая идея:
  workflow.sleep() — *durable* timer. Если worker упадёт во время
  30-дневного sleep, при восстановлении Temporal продолжит ОТ НУЛЯ
  отсчёт оставшегося времени. Это НЕ Thread.sleep.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from enum import Enum

from temporalio import activity, workflow
from temporalio.common import RetryPolicy


# =========================================================================
# Data Models
# =========================================================================

class SubscriptionStatus(Enum):
    TRIAL = "trial"
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


@dataclass
class SubscriptionInput:
    """Вход: данные подписки."""
    user_id: str
    plan: str = "premium"
    trial_days: int = 7
    billing_cycle_days: int = 30
    max_billing_cycles: int = 12  # Макс. 12 месяцев


@dataclass
class SubscriptionResult:
    """Результат workflow."""
    user_id: str
    final_status: SubscriptionStatus
    total_charged: float = 0.0
    billing_cycles_completed: int = 0
    events: list[str] = field(default_factory=list)


# =========================================================================
# Activities
# =========================================================================

@activity.defn
async def send_trial_started(user_id: str, plan: str) -> bool:
    """Уведомление: trial начался."""
    activity.logger.info(f"Trial started for {user_id} on plan {plan}")
    return True


@activity.defn
async def send_trial_ending_reminder(user_id: str, days_left: int) -> bool:
    """Напоминание: trial заканчивается."""
    activity.logger.info(f"Trial ending reminder for {user_id}: {days_left} days left")
    return True


@activity.defn
async def charge_subscription(user_id: str, plan: str, cycle: int) -> dict:
    """Списание за подписку."""
    amount = {"basic": 9.99, "premium": 19.99, "enterprise": 49.99}.get(plan, 9.99)
    activity.logger.info(f"Charging {user_id} ${amount} for cycle {cycle}")
    return {
        "user_id": user_id,
        "amount": amount,
        "cycle": cycle,
        "success": True,
    }


@activity.defn
async def send_payment_receipt(user_id: str, amount: float, cycle: int) -> bool:
    """Отправка чека."""
    activity.logger.info(f"Receipt sent to {user_id}: ${amount} for cycle {cycle}")
    return True


@activity.defn
async def send_cancellation_confirmation(user_id: str) -> bool:
    """Подтверждение отмены."""
    activity.logger.info(f"Cancellation confirmed for {user_id}")
    return True


# =========================================================================
# Subscription Workflow
# =========================================================================

@workflow.defn
class SubscriptionWorkflow:
    """
    Subscription Lifecycle Workflow.

    Жизненный цикл:
      1. Trial period — workflow.sleep(trial_days)
      2. Reminder — за 1 день до конца trial
      3. Monthly billing — цикл charge + sleep(30 дней)
      4. В любой момент — cancellation через signal

    Все sleep'ы — durable: переживают перезапуски.
    Cancellation — через signal, прерывает любой sleep.
    """

    def __init__(self):
        self._cancelled = False
        self._status = SubscriptionStatus.TRIAL
        self._events: list[str] = []

    # ---------------------------------------------------------------
    # Signal: отмена подписки
    # ---------------------------------------------------------------

    @workflow.signal
    async def cancel_subscription(self, reason: str = "") -> None:
        """Signal: отменить подписку."""
        self._cancelled = True
        self._events.append(f"Cancellation requested: {reason}")

    # ---------------------------------------------------------------
    # Query: текущий статус
    # ---------------------------------------------------------------

    @workflow.query
    def get_status(self) -> str:
        return self._status.value

    @workflow.query
    def get_events(self) -> list[str]:
        return list(self._events)

    # ---------------------------------------------------------------
    # Main lifecycle
    # ---------------------------------------------------------------

    @workflow.run
    async def run(self, input: SubscriptionInput) -> SubscriptionResult:
        total_charged = 0.0
        cycles_completed = 0

        # === Phase 1: Trial ===
        self._status = SubscriptionStatus.TRIAL
        self._events.append(f"Trial started: {input.plan}")

        await workflow.execute_activity(
            send_trial_started,
            args=[input.user_id, input.plan],
            start_to_close_timeout=timedelta(seconds=10),
        )

        # Ждём (trial_days - 1) дней, потом напоминание
        if input.trial_days > 1:
            # workflow.sleep — durable timer!
            await workflow.sleep(timedelta(days=input.trial_days - 1))

            if self._cancelled:
                return self._build_result(input.user_id, total_charged, cycles_completed)

            # Reminder
            await workflow.execute_activity(
                send_trial_ending_reminder,
                args=[input.user_id, 1],
                start_to_close_timeout=timedelta(seconds=10),
            )
            self._events.append("Trial ending reminder sent")

            # Последний день trial
            await workflow.sleep(timedelta(days=1))
        else:
            await workflow.sleep(timedelta(days=input.trial_days))

        if self._cancelled:
            return self._build_result(input.user_id, total_charged, cycles_completed)

        # === Phase 2: Billing cycles ===
        self._status = SubscriptionStatus.ACTIVE
        self._events.append("Trial ended, billing started")

        for cycle in range(1, input.max_billing_cycles + 1):
            if self._cancelled:
                break

            # Charge
            payment = await workflow.execute_activity(
                charge_subscription,
                args=[input.user_id, input.plan, cycle],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=RetryPolicy(maximum_attempts=3),
            )

            if payment["success"]:
                amount = payment["amount"]
                total_charged += amount
                cycles_completed = cycle
                self._events.append(f"Cycle {cycle}: charged ${amount}")

                # Receipt
                await workflow.execute_activity(
                    send_payment_receipt,
                    args=[input.user_id, amount, cycle],
                    start_to_close_timeout=timedelta(seconds=10),
                )
            else:
                self._status = SubscriptionStatus.PAST_DUE
                self._events.append(f"Cycle {cycle}: payment failed")
                break

            # Ждём следующий цикл — durable sleep
            if cycle < input.max_billing_cycles:
                # Ожидаем billing_cycle_days ИЛИ cancellation signal
                try:
                    await workflow.wait_condition(
                        lambda: self._cancelled,
                        timeout=timedelta(days=input.billing_cycle_days),
                    )
                except TimeoutError:
                    # Timeout = прошёл полный цикл, продолжаем billing
                    pass

        return self._build_result(input.user_id, total_charged, cycles_completed)

    def _build_result(
        self, user_id: str, total_charged: float, cycles: int
    ) -> SubscriptionResult:
        if self._cancelled:
            self._status = SubscriptionStatus.CANCELLED
            self._events.append("Subscription cancelled")
        elif self._status == SubscriptionStatus.ACTIVE:
            self._status = SubscriptionStatus.EXPIRED
            self._events.append("Subscription expired (max cycles reached)")

        return SubscriptionResult(
            user_id=user_id,
            final_status=self._status,
            total_charged=total_charged,
            billing_cycles_completed=cycles,
            events=self._events,
        )
