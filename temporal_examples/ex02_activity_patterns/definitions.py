"""
Example 02 — Activity Patterns: retry, heartbeat, cancellation.

Демонстрирует:
  - RetryPolicy с настройкой backoff и non-retryable errors
  - activity.heartbeat() — отчёт о прогрессе для long-running activities
  - Cancellation handling — graceful shutdown при отмене workflow
  - Разные виды timeout: start_to_close, schedule_to_close, heartbeat_timeout

Сценарий: File Processing Pipeline
  - Загрузка файлов → обработка с прогрессом → вызов внешнего API

Ключевая идея:
  Activity heartbeat позволяет Temporal отслеживать, что activity жив.
  При heartbeat_timeout Temporal перезапустит activity на другом worker'е.
  Heartbeat details используются для возобновления с последней позиции.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from temporalio import activity, workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError


# =========================================================================
# Data Models
# =========================================================================

@dataclass
class FileProcessingInput:
    """Вход: список файлов для обработки."""
    file_paths: list[str]
    output_dir: str = "/tmp/processed"


@dataclass
class FileProcessingResult:
    """Результат обработки файлов."""
    processed_count: int
    failed_count: int
    results: list[dict]


@dataclass
class APICallInput:
    """Параметры вызова внешнего API."""
    url: str
    method: str = "POST"
    payload: dict | None = None
    timeout_seconds: int = 30


@dataclass
class APICallResult:
    """Результат вызова API."""
    status_code: int
    body: dict
    success: bool


# =========================================================================
# Activities с разными паттернами
# =========================================================================

@activity.defn
async def process_files_with_heartbeat(input: FileProcessingInput) -> FileProcessingResult:
    """
    Long-running activity с heartbeat.

    heartbeat() делает две вещи:
      1. Сообщает Temporal, что activity жив (иначе — heartbeat_timeout)
      2. Передаёт details — прогресс, который доступен при retry

    При перезапуске activity может получить последний heartbeat detail
    через activity.info().heartbeat_details и продолжить с того места.
    """
    results = []
    failed = 0

    # Проверяем, есть ли сохранённый прогресс от предыдущего запуска
    start_index = 0
    heartbeat_details = activity.info().heartbeat_details
    if heartbeat_details:
        start_index = heartbeat_details[0]
        activity.logger.info(f"Resuming from index {start_index}")

    for i in range(start_index, len(input.file_paths)):
        file_path = input.file_paths[i]

        # Проверяем, не отменён ли workflow
        if activity.is_cancelled():
            activity.logger.info("Activity cancelled, stopping gracefully")
            break

        # Mock обработка файла
        try:
            activity.logger.info(f"Processing file {i + 1}/{len(input.file_paths)}: {file_path}")
            results.append({
                "file": file_path,
                "status": "processed",
                "size_bytes": len(file_path) * 100,  # mock
            })
        except Exception as e:
            failed += 1
            results.append({
                "file": file_path,
                "status": "failed",
                "error": str(e),
            })

        # Heartbeat с текущим прогрессом
        activity.heartbeat(i + 1)

    return FileProcessingResult(
        processed_count=len(results) - failed,
        failed_count=failed,
        results=results,
    )


@activity.defn
async def call_external_api(input: APICallInput) -> APICallResult:
    """
    Вызов внешнего API с настраиваемым retry.

    Пример non-retryable ошибок:
      - 400 Bad Request — повтор не поможет
      - 401 Unauthorized — повтор не поможет

    Retryable ошибки:
      - 500 Internal Server Error
      - 503 Service Unavailable
      - Timeout
    """
    activity.logger.info(f"Calling {input.method} {input.url}")

    # Mock: имитируем разные ответы в зависимости от URL
    if "error" in input.url:
        raise ApplicationError(
            "API returned 400 Bad Request",
            type="BadRequest",
            non_retryable=True,  # Temporal не будет retry
        )

    if "timeout" in input.url:
        raise ApplicationError(
            "API request timed out",
            type="Timeout",
            non_retryable=False,  # Temporal будет retry
        )

    return APICallResult(
        status_code=200,
        body={"result": "success", "url": input.url},
        success=True,
    )


@activity.defn
async def cleanup_resources(resource_ids: list[str]) -> dict:
    """Activity для очистки ресурсов при отмене."""
    activity.logger.info(f"Cleaning up {len(resource_ids)} resources")
    return {
        "cleaned": resource_ids,
        "count": len(resource_ids),
    }


# =========================================================================
# Workflow с activity patterns
# =========================================================================

@workflow.defn
class FileProcessingWorkflow:
    """
    File Processing Pipeline.

    Демонстрирует:
      - heartbeat для отслеживания прогресса
      - Разные retry policy для разных типов activity
      - Graceful cancellation
    """

    @workflow.run
    async def run(self, input: FileProcessingInput) -> FileProcessingResult:
        # Activity с heartbeat — long-running, мягкий retry
        processing_result = await workflow.execute_activity(
            process_files_with_heartbeat,
            input,
            start_to_close_timeout=timedelta(minutes=10),
            heartbeat_timeout=timedelta(seconds=30),
            retry_policy=RetryPolicy(
                initial_interval=timedelta(seconds=2),
                backoff_coefficient=2.0,
                maximum_attempts=3,
            ),
        )

        # Вызов API — быстрый, строгий retry
        api_result = await workflow.execute_activity(
            call_external_api,
            APICallInput(
                url="https://api.example.com/notify",
                payload={"processed": processing_result.processed_count},
            ),
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=RetryPolicy(
                initial_interval=timedelta(seconds=1),
                maximum_attempts=5,
                non_retryable_error_types=["BadRequest", "Unauthorized"],
            ),
        )

        return processing_result
