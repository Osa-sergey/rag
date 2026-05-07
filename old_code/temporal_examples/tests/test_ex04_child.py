"""
Тесты для Example 04: Child Workflows & Continue-As-New.
"""

import pytest

from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from temporal_examples.ex04_child_workflows.definitions import (
    BatchProcessingWorkflow,
    ChunkProcessingWorkflow,
    IterativeProcessingWorkflow,
    BatchInput,
    ChunkInput,
    ContinueAsNewState,
    process_single_item,
    aggregate_results,
)


TASK_QUEUE = "test-batch"
ALL_ACTIVITIES = [process_single_item, aggregate_results]


class TestChunkProcessingWorkflow:
    """Тесты child workflow для обработки чанка."""

    @pytest.mark.asyncio
    async def test_process_chunk(self):
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[ChunkProcessingWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                result = await env.client.execute_workflow(
                    ChunkProcessingWorkflow.run,
                    ChunkInput(chunk_id=0, items=["a", "b", "c"]),
                    id="test-chunk-0",
                    task_queue=TASK_QUEUE,
                )

                assert result.chunk_id == 0
                assert result.processed_count == 3
                assert len(result.results) == 3


class TestBatchProcessingWorkflow:
    """Тесты parent workflow с child workflows."""

    @pytest.mark.asyncio
    async def test_batch_processing(self):
        """Parent делит на чанки по 3, запускает child'ы."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[BatchProcessingWorkflow, ChunkProcessingWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                result = await env.client.execute_workflow(
                    BatchProcessingWorkflow.run,
                    BatchInput(items=["a", "b", "c", "d", "e"], batch_size=3),
                    id="test-batch-001",
                    task_queue=TASK_QUEUE,
                )

                assert result.total_processed == 5
                assert len(result.results) == 5

    @pytest.mark.asyncio
    async def test_empty_batch(self):
        """Пустой batch."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[BatchProcessingWorkflow, ChunkProcessingWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                result = await env.client.execute_workflow(
                    BatchProcessingWorkflow.run,
                    BatchInput(items=[]),
                    id="test-batch-empty",
                    task_queue=TASK_QUEUE,
                )
                assert result.total_processed == 0


class TestIterativeProcessingWorkflow:
    """Тесты workflow с continue-as-new."""

    @pytest.mark.asyncio
    async def test_iterative_processing(self):
        """Обработка через continue-as-new."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[IterativeProcessingWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                result = await env.client.execute_workflow(
                    IterativeProcessingWorkflow.run,
                    ContinueAsNewState(
                        remaining_items=["x", "y", "z", "w"],
                        already_processed=0,
                        iteration=0,
                        results=[],
                    ),
                    id="test-iterative-001",
                    task_queue=TASK_QUEUE,
                )

                assert result.total_processed == 4
                assert len(result.results) == 4

    @pytest.mark.asyncio
    async def test_empty_state(self):
        """Пустое состояние → сразу завершение."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[IterativeProcessingWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                result = await env.client.execute_workflow(
                    IterativeProcessingWorkflow.run,
                    ContinueAsNewState(
                        remaining_items=[],
                        already_processed=5,
                        iteration=3,
                        results=[{"item": "prev", "result": "done"}],
                    ),
                    id="test-iterative-empty",
                    task_queue=TASK_QUEUE,
                )
                assert result.total_processed == 5
