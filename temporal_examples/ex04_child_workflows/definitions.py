"""
Example 04 — Child Workflows & Continue-As-New.

Демонстрирует:
  - workflow.execute_child_workflow() — запуск дочерних workflow
  - workflow.continue_as_new() — перезапуск с новым состоянием
  - ParentClosePolicy — что делать с child при завершении parent

Сценарий: Batch Processing
  - Parent получает большой набор данных
  - Делит на чанки → запускает child workflow для каждого
  - Continue-as-new предотвращает рост истории событий

Ключевая идея:
  Child workflow — полноценный workflow со своей историей.
  При большом количестве событий (>10K) workflow нужно "обновить"
  через continue_as_new, иначе история станет слишком большой.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from temporalio import activity, workflow
from temporalio.common import RetryPolicy


# =========================================================================
# Data Models
# =========================================================================

@dataclass
class BatchInput:
    """Вход для batch processing."""
    items: list[str]
    batch_size: int = 3
    max_iterations: int = 100


@dataclass
class BatchResult:
    """Результат обработки всего batch."""
    total_processed: int
    results: list[dict]


@dataclass
class ChunkInput:
    """Вход для обработки одного чанка."""
    chunk_id: int
    items: list[str]


@dataclass
class ChunkResult:
    """Результат обработки чанка."""
    chunk_id: int
    processed_count: int
    results: list[dict]


@dataclass
class ContinueAsNewState:
    """Состояние для continue-as-new."""
    remaining_items: list[str]
    already_processed: int
    iteration: int
    results: list[dict]


# =========================================================================
# Activities
# =========================================================================

@activity.defn
async def process_single_item(item: str) -> dict:
    """Обработка одного элемента."""
    activity.logger.info(f"Processing item: {item}")
    return {
        "item": item,
        "result": f"processed-{item.upper()}",
        "status": "success",
    }


@activity.defn
async def aggregate_results(results: list[dict]) -> dict:
    """Агрегация результатов."""
    activity.logger.info(f"Aggregating {len(results)} results")
    return {
        "total": len(results),
        "successful": sum(1 for r in results if r.get("status") == "success"),
        "summary": "aggregation complete",
    }


# =========================================================================
# Child Workflow: обработка одного чанка
# =========================================================================

@workflow.defn
class ChunkProcessingWorkflow:
    """
    Child Workflow — обрабатывает один чанк данных.

    Каждый child имеет свою историю событий, свой retry,
    и может быть перезапущен независимо от parent.
    """

    @workflow.run
    async def run(self, input: ChunkInput) -> ChunkResult:
        results = []

        for item in input.items:
            result = await workflow.execute_activity(
                process_single_item,
                item,
                start_to_close_timeout=timedelta(seconds=10),
            )
            results.append(result)

        return ChunkResult(
            chunk_id=input.chunk_id,
            processed_count=len(results),
            results=results,
        )


# =========================================================================
# Parent Workflow: делит данные на чанки
# =========================================================================

@workflow.defn
class BatchProcessingWorkflow:
    """
    Parent Workflow — batch processing с child workflows.

    Разбивает данные на чанки и запускает child workflow для каждого.
    Все child'ы запускаются параллельно (asyncio.gather).
    """

    @workflow.run
    async def run(self, input: BatchInput) -> BatchResult:
        # Делим данные на чанки
        chunks = []
        for i in range(0, len(input.items), input.batch_size):
            chunk = input.items[i : i + input.batch_size]
            chunks.append(ChunkInput(chunk_id=i // input.batch_size, items=chunk))

        # Запускаем child workflows
        # В реальности можно использовать asyncio.gather для параллельности
        all_results = []

        for chunk in chunks:
            chunk_result = await workflow.execute_child_workflow(
                ChunkProcessingWorkflow.run,
                chunk,
                id=f"chunk-{chunk.chunk_id}",
            )
            all_results.extend(chunk_result.results)

        # Агрегация
        await workflow.execute_activity(
            aggregate_results,
            all_results,
            start_to_close_timeout=timedelta(seconds=10),
        )

        return BatchResult(
            total_processed=len(all_results),
            results=all_results,
        )


# =========================================================================
# Continue-As-New Workflow
# =========================================================================

@workflow.defn
class IterativeProcessingWorkflow:
    """
    Workflow с continue-as-new.

    Проблема: при обработке миллионов элементов история событий
    workflow становится огромной (>50K events). Temporal не сможет
    эффективно её переиграть при восстановлении.

    Решение: continue_as_new() — завершает текущий workflow и
    немедленно стартует новый с обновлённым состоянием.
    История начинается заново, но бизнес-логика продолжается.
    """

    @workflow.run
    async def run(self, state: ContinueAsNewState) -> BatchResult:
        if not state.remaining_items:
            # Все элементы обработаны — возвращаем результат
            return BatchResult(
                total_processed=state.already_processed,
                results=state.results,
            )

        if state.iteration >= state.remaining_items.__len__():
            # Защита от бесконечного цикла
            return BatchResult(
                total_processed=state.already_processed,
                results=state.results,
            )

        # Обрабатываем batch элементов
        batch = state.remaining_items[:3]  # По 3 за итерацию
        batch_results = []

        for item in batch:
            result = await workflow.execute_activity(
                process_single_item,
                item,
                start_to_close_timeout=timedelta(seconds=10),
            )
            batch_results.append(result)

        new_remaining = state.remaining_items[3:]
        new_results = state.results + batch_results
        new_processed = state.already_processed + len(batch_results)

        if new_remaining:
            # Ещё есть данные — continue as new
            workflow.continue_as_new(
                ContinueAsNewState(
                    remaining_items=new_remaining,
                    already_processed=new_processed,
                    iteration=state.iteration + 1,
                    results=new_results,
                )
            )

        # Все данные обработаны
        return BatchResult(
            total_processed=new_processed,
            results=new_results,
        )
