"""
Example 03 — Signals & Queries: реактивное взаимодействие с workflow.

Демонстрирует:
  - @workflow.signal — отправка событий в running workflow
  - @workflow.query — синхронный запрос состояния workflow
  - workflow.wait_condition() — ожидание условия (durable)

Сценарий: Approval Workflow
  1. Submit request → workflow стартует и ожидает одобрения
  2. Approver отправляет signal (approve/reject)
  3. Любой может запросить текущий статус через query

Ключевая идея:
  Signal — асинхронное сообщение в running workflow.
  Query — синхронный запрос состояния, не меняющий workflow.
  wait_condition — durable wait, переживающий перезапуски.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

from temporalio import activity, workflow
from temporalio.common import RetryPolicy


# =========================================================================
# Data Models
# =========================================================================

class ApprovalStatus(Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    TIMED_OUT = "timed_out"


@dataclass
class ApprovalRequest:
    """Запрос на одобрение."""
    request_id: str
    requester: str
    description: str
    amount: float
    auto_approve_below: float = 100.0  # Автоодобрение для мелких сумм


@dataclass
class ApprovalDecision:
    """Решение по запросу (приходит через signal)."""
    approved: bool
    approver: str
    comment: str = ""


@dataclass
class ApprovalResult:
    """Результат workflow."""
    request_id: str
    status: ApprovalStatus
    decision: ApprovalDecision | None = None
    processed_at: str = ""


# =========================================================================
# Activities
# =========================================================================

@activity.defn
async def notify_approvers(request: ApprovalRequest) -> bool:
    """Уведомить approver'ов о новом запросе."""
    activity.logger.info(
        f"Notifying approvers about request {request.request_id} "
        f"from {request.requester} for ${request.amount}"
    )
    return True


@activity.defn
async def process_approved_request(request_id: str, approver: str) -> dict:
    """Обработать одобренный запрос."""
    activity.logger.info(f"Processing approved request {request_id} by {approver}")
    return {"request_id": request_id, "action": "executed", "approver": approver}


@activity.defn
async def process_rejected_request(request_id: str, reason: str) -> dict:
    """Обработать отклонённый запрос."""
    activity.logger.info(f"Request {request_id} rejected: {reason}")
    return {"request_id": request_id, "action": "cancelled", "reason": reason}


# =========================================================================
# Workflow с signals и queries
# =========================================================================

@workflow.defn
class ApprovalWorkflow:
    """
    Approval Workflow.

    Жизненный цикл:
      1. Получает запрос → уведомляет approver'ов
      2. Ожидает signal (approve/reject) или timeout
      3. Обрабатывает решение
      4. В любой момент можно запросить статус через query

    Демонстрирует:
      - Signal: внешнее событие, меняющее состояние workflow
      - Query: чтение состояния без side effects
      - wait_condition: durable wait на условие + timeout
    """

    def __init__(self):
        self._status: ApprovalStatus = ApprovalStatus.PENDING
        self._decision: ApprovalDecision | None = None
        self._history: list[str] = []

    # ---------------------------------------------------------------
    # Signals: внешние события
    # ---------------------------------------------------------------

    @workflow.signal
    async def approve(self, approver: str, comment: str = "") -> None:
        """Signal: одобрить запрос."""
        self._decision = ApprovalDecision(
            approved=True,
            approver=approver,
            comment=comment,
        )
        self._history.append(f"Approved by {approver}")

    @workflow.signal
    async def reject(self, approver: str, reason: str = "") -> None:
        """Signal: отклонить запрос."""
        self._decision = ApprovalDecision(
            approved=False,
            approver=approver,
            comment=reason,
        )
        self._history.append(f"Rejected by {approver}: {reason}")

    # ---------------------------------------------------------------
    # Queries: чтение состояния
    # ---------------------------------------------------------------

    @workflow.query
    def get_status(self) -> str:
        """Query: текущий статус запроса."""
        return self._status.value

    @workflow.query
    def get_history(self) -> list[str]:
        """Query: история событий."""
        return list(self._history)

    # ---------------------------------------------------------------
    # Main workflow logic
    # ---------------------------------------------------------------

    @workflow.run
    async def run(self, request: ApprovalRequest) -> ApprovalResult:
        self._history.append(f"Request submitted by {request.requester}")

        # Auto-approve для сумм ниже порога
        if request.amount < request.auto_approve_below:
            self._status = ApprovalStatus.APPROVED
            self._history.append(
                f"Auto-approved (amount ${request.amount} < ${request.auto_approve_below})"
            )
            return ApprovalResult(
                request_id=request.request_id,
                status=ApprovalStatus.APPROVED,
                decision=ApprovalDecision(
                    approved=True, approver="system", comment="Auto-approved"
                ),
            )

        # Уведомляем approver'ов
        await workflow.execute_activity(
            notify_approvers,
            request,
            start_to_close_timeout=timedelta(seconds=10),
        )
        self._history.append("Approvers notified")

        # Ожидаем signal (approve/reject) с timeout
        try:
            await workflow.wait_condition(
                lambda: self._decision is not None,
                timeout=timedelta(hours=24),  # В тестах — мгновенно
            )
        except TimeoutError:
            self._status = ApprovalStatus.TIMED_OUT
            self._history.append("Request timed out after 24h")
            return ApprovalResult(
                request_id=request.request_id,
                status=ApprovalStatus.TIMED_OUT,
            )

        # Обрабатываем решение
        if self._decision and self._decision.approved:
            self._status = ApprovalStatus.APPROVED
            await workflow.execute_activity(
                process_approved_request,
                args=[request.request_id, self._decision.approver],
                start_to_close_timeout=timedelta(seconds=10),
            )
        else:
            self._status = ApprovalStatus.REJECTED
            reason = self._decision.comment if self._decision else "No reason"
            await workflow.execute_activity(
                process_rejected_request,
                args=[request.request_id, reason],
                start_to_close_timeout=timedelta(seconds=10),
            )

        return ApprovalResult(
            request_id=request.request_id,
            status=self._status,
            decision=self._decision,
            processed_at=workflow.now().isoformat(),
        )
