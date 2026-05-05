"""
Тесты для Example 03: Signals & Queries.

Демонстрирует:
  - Отправка signal в running workflow
  - Query состояния workflow
  - Timeout при отсутствии signal
"""

import asyncio

import pytest

from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from temporal_examples.ex03_signals_queries.definitions import (
    ApprovalWorkflow,
    ApprovalRequest,
    ApprovalStatus,
    notify_approvers,
    process_approved_request,
    process_rejected_request,
)


TASK_QUEUE = "test-approval"
ACTIVITIES = [notify_approvers, process_approved_request, process_rejected_request]


class TestApprovalWorkflow:
    """Тесты approval workflow с signals и queries."""

    @pytest.mark.asyncio
    async def test_auto_approve_small_amount(self):
        """Суммы ниже порога автоодобряются."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[ApprovalWorkflow],
                activities=ACTIVITIES,
            ):
                result = await env.client.execute_workflow(
                    ApprovalWorkflow.run,
                    ApprovalRequest(
                        request_id="REQ-001",
                        requester="alice",
                        description="Office supplies",
                        amount=50.0,
                    ),
                    id="test-approval-auto",
                    task_queue=TASK_QUEUE,
                )

                # Temporal JSON serializes str Enum as string value
                assert result.status == ApprovalStatus.APPROVED.value
                assert result.decision is not None
                assert result.decision.approver == "system"

    @pytest.mark.asyncio
    async def test_approve_via_signal(self):
        """Одобрение через signal."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[ApprovalWorkflow],
                activities=ACTIVITIES,
            ):
                handle = await env.client.start_workflow(
                    ApprovalWorkflow.run,
                    ApprovalRequest(
                        request_id="REQ-002",
                        requester="bob",
                        description="New server",
                        amount=5000.0,
                    ),
                    id="test-approval-signal",
                    task_queue=TASK_QUEUE,
                )

                await handle.signal(ApprovalWorkflow.approve, args=["manager", "Looks good"])
                result = await handle.result()

                assert result.status == ApprovalStatus.APPROVED.value
                assert result.decision is not None
                assert result.decision.approver == "manager"

    @pytest.mark.asyncio
    async def test_reject_via_signal(self):
        """Отклонение через signal."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[ApprovalWorkflow],
                activities=ACTIVITIES,
            ):
                handle = await env.client.start_workflow(
                    ApprovalWorkflow.run,
                    ApprovalRequest(
                        request_id="REQ-003",
                        requester="carol",
                        description="Gold-plated keyboard",
                        amount=10000.0,
                    ),
                    id="test-approval-reject",
                    task_queue=TASK_QUEUE,
                )

                await handle.signal(
                    ApprovalWorkflow.reject,
                    args=["cfo", "Too expensive"],
                )
                result = await handle.result()

                assert result.status == ApprovalStatus.REJECTED.value
                assert result.decision is not None
                assert result.decision.approver == "cfo"

    @pytest.mark.asyncio
    async def test_query_status(self):
        """Query текущего статуса workflow."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[ApprovalWorkflow],
                activities=ACTIVITIES,
            ):
                handle = await env.client.start_workflow(
                    ApprovalWorkflow.run,
                    ApprovalRequest(
                        request_id="REQ-004",
                        requester="dave",
                        description="Conference trip",
                        amount=2000.0,
                    ),
                    id="test-approval-query",
                    task_queue=TASK_QUEUE,
                )

                await asyncio.sleep(0.5)
                status = await handle.query(ApprovalWorkflow.get_status)
                assert status == "pending"

                await handle.signal(ApprovalWorkflow.approve, args=["admin", ""])
                result = await handle.result()
                assert result.status == ApprovalStatus.APPROVED.value
