"""
Тесты для Example 02: Activity Patterns.

Тестирует heartbeat, non-retryable errors, cancellation.
"""

import pytest

from temporalio.testing import ActivityEnvironment, WorkflowEnvironment
from temporalio.worker import Worker

from temporal_examples.ex02_activity_patterns.definitions import (
    FileProcessingWorkflow,
    FileProcessingInput,
    APICallInput,
    process_files_with_heartbeat,
    call_external_api,
    cleanup_resources,
)


class TestProcessFilesWithHeartbeat:
    """Тесты activity с heartbeat."""

    @pytest.mark.asyncio
    async def test_process_files(self):
        env = ActivityEnvironment()
        input = FileProcessingInput(
            file_paths=["file1.txt", "file2.txt", "file3.txt"]
        )
        result = await env.run(process_files_with_heartbeat, input)
        assert result.processed_count == 3
        assert result.failed_count == 0
        assert len(result.results) == 3

    @pytest.mark.asyncio
    async def test_empty_files(self):
        env = ActivityEnvironment()
        input = FileProcessingInput(file_paths=[])
        result = await env.run(process_files_with_heartbeat, input)
        assert result.processed_count == 0


class TestCallExternalAPI:
    """Тесты API activity с разными типами ошибок."""

    @pytest.mark.asyncio
    async def test_success(self):
        env = ActivityEnvironment()
        input = APICallInput(url="https://api.example.com/ok")
        result = await env.run(call_external_api, input)
        assert result.success is True
        assert result.status_code == 200

    @pytest.mark.asyncio
    async def test_non_retryable_error(self):
        """URL с 'error' вызывает non-retryable ApplicationError."""
        from temporalio.exceptions import ApplicationError

        env = ActivityEnvironment()
        input = APICallInput(url="https://api.example.com/error")
        with pytest.raises(ApplicationError, match="400 Bad Request"):
            await env.run(call_external_api, input)

    @pytest.mark.asyncio
    async def test_retryable_error(self):
        """URL с 'timeout' вызывает retryable ApplicationError."""
        from temporalio.exceptions import ApplicationError

        env = ActivityEnvironment()
        input = APICallInput(url="https://api.example.com/timeout")
        with pytest.raises(ApplicationError, match="timed out"):
            await env.run(call_external_api, input)


class TestCleanupResources:
    """Тест cleanup activity."""

    @pytest.mark.asyncio
    async def test_cleanup(self):
        env = ActivityEnvironment()
        result = await env.run(cleanup_resources, ["res-1", "res-2"])
        assert result["count"] == 2
        assert result["cleaned"] == ["res-1", "res-2"]


class TestFileProcessingWorkflow:
    """Интеграционный тест workflow."""

    @pytest.mark.asyncio
    async def test_full_workflow(self):
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue="test-files",
                workflows=[FileProcessingWorkflow],
                activities=[
                    process_files_with_heartbeat,
                    call_external_api,
                    cleanup_resources,
                ],
            ):
                result = await env.client.execute_workflow(
                    FileProcessingWorkflow.run,
                    FileProcessingInput(
                        file_paths=["a.txt", "b.txt"],
                    ),
                    id="test-files-001",
                    task_queue="test-files",
                )
                assert result.processed_count == 2
