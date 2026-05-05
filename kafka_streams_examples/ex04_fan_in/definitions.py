"""
Example 04 — Fan-In Aggregation.

Демонстрирует:
  - Сбор результатов параллельных пайплайнов
  - group_by для маршрутизации по dialog_id
  - Table для accumulation + completion check

Сценарий: Multi-Pipeline Dialog
  Agent запускает 3 pipeline параллельно (по одному dialog_id).
  Каждый шлёт результат → fan-in собирает все 3 → отправляет
  агрегированный ответ.

Ключевая идея:
  Fan-in = обратная операция fan-out.
  Kafka Streams (Faust) позволяет группировать по ключу
  и аккумулировать результаты в Table.
"""

from __future__ import annotations

import json

import faust


# =========================================================================
# App
# =========================================================================

app = faust.App(
    "fan-in",
    broker="kafka://localhost:9092",
    store="memory://",
)


# =========================================================================
# Models
# =========================================================================

class PipelineResult(faust.Record):
    """Результат одного pipeline."""
    dialog_id: str
    pipeline_name: str
    result: dict = {}
    success: bool = True


class AggregatedResult(faust.Record):
    """Агрегированный результат всех pipeline."""
    dialog_id: str
    total_pipelines: int
    successful: int
    failed: int
    results: dict = {}      # pipeline_name → result
    complete: bool = False


class DialogExpectation(faust.Record):
    """Ожидание: сколько pipeline результатов ждём."""
    dialog_id: str
    expected_count: int
    pipeline_names: list = []


# =========================================================================
# Topics
# =========================================================================

results_topic = app.topic("pipeline.results", value_type=PipelineResult)
expectations_topic = app.topic("dialog.expectations", value_type=DialogExpectation)
aggregated_topic = app.topic("dialog.aggregated", value_type=AggregatedResult)


# =========================================================================
# Tables
# =========================================================================

# Сколько pipeline ожидаем для каждого dialog
dialog_expectations = app.Table("dialog-expectations", default=int)

# Накопленные результаты
dialog_results = app.Table("dialog-results", default=dict)


# =========================================================================
# Agents
# =========================================================================

@app.agent(expectations_topic)
async def register_expectations(stream):
    """
    Регистрация ожиданий: сколько pipeline ожидаем для dialog.

    Вызывается Agent'ом при запуске параллельных пайплайнов.
    """
    async for expectation in stream:
        dialog_expectations[expectation.dialog_id] = expectation.expected_count


@app.agent(results_topic, sink=[aggregated_topic])
async def aggregate_results(stream):
    """
    Fan-In: сбор результатов и проверка готовности.

    1. Получаем result
    2. Сохраняем в Table по dialog_id
    3. Проверяем: все ли pipeline завершены?
    4. Если да → emit AggregatedResult
    """
    async for result in stream.group_by(PipelineResult.dialog_id):
        dialog_id = result.dialog_id

        # Обновляем accumulated results
        current = dialog_results.get(dialog_id, {})
        if not isinstance(current, dict):
            current = {}
        current[result.pipeline_name] = {
            "result": result.result,
            "success": result.success,
        }
        dialog_results[dialog_id] = current

        # Проверяем: все ли пришли?
        expected = dialog_expectations.get(dialog_id, 0)
        collected = len(current)

        if expected > 0 and collected >= expected:
            # Все pipeline завершены → агрегируем
            successful = sum(1 for v in current.values() if v.get("success"))
            failed = collected - successful

            yield AggregatedResult(
                dialog_id=dialog_id,
                total_pipelines=collected,
                successful=successful,
                failed=failed,
                results=current,
                complete=True,
            )
