"""
Example 03 — Sensors & Queues: event-driven запуск пайплайнов.

Демонстрирует:
  - @sensor — опрос внешнего источника для запуска job
  - Mock-очередь (имитация RabbitMQ / Redis Queue)
  - RunRequest — запуск job с динамической конфигурацией
  - Callback pattern: результат обработки публикуется обратно в очередь
  - RunStatusSensor — реакция на завершение job

В Airflow sensor — это задача, которая занимает слот в рабочем пуле
и может работать вечно. В Dagster sensor — лёгкий процесс,
вызываемый демоном, который не блокирует ресурсы.

Источник: https://habr.com/ru/articles/867132/
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

from dagster import (
    asset,
    sensor,
    define_asset_job,
    Definitions,
    RunRequest,
    RunConfig,
    SensorEvaluationContext,
    AssetSelection,
    SkipReason,
    ConfigurableResource,
)


# ---------------------------------------------------------------------------
# Mock Message Queue — имитация RabbitMQ / Redis
# ---------------------------------------------------------------------------

@dataclass
class MockMessageQueue:
    """
    In-memory очередь, имитирующая брокер сообщений.
    Поддерживает publish/consume и отдельные «топики».
    """
    _queues: dict[str, deque] = field(default_factory=dict)

    def publish(self, topic: str, message: dict) -> None:
        if topic not in self._queues:
            self._queues[topic] = deque()
        self._queues[topic].append(message)

    def consume(self, topic: str) -> dict | None:
        q = self._queues.get(topic, deque())
        return q.popleft() if q else None

    def peek(self, topic: str) -> dict | None:
        q = self._queues.get(topic, deque())
        return q[0] if q else None

    def size(self, topic: str) -> int:
        return len(self._queues.get(topic, deque()))


# Глобальный экземпляр очереди (в реальности — подключение к RabbitMQ)
message_queue = MockMessageQueue()

INCOMING_TOPIC = "incoming_tasks"
RESULTS_TOPIC = "processing_results"


# ---------------------------------------------------------------------------
# Resource: обёртка над очередью
# ---------------------------------------------------------------------------

class QueueResource(ConfigurableResource):
    """Dagster-ресурс для доступа к очереди из assets."""
    topic: str = RESULTS_TOPIC

    def publish_result(self, result: dict) -> None:
        message_queue.publish(self.topic, result)


# ---------------------------------------------------------------------------
# Assets: обработка задачи из очереди
# ---------------------------------------------------------------------------

@asset(group_name="queue_processing")
def process_task(context) -> dict:
    """
    Обрабатывает задачу. В реальном мире — сложная логика.
    Конфигурация приходит от sensor через RunConfig.
    """
    task_data = context.run.run_config.get("ops", {}).get(
        "process_task", {}
    ).get("config", {})

    task_id = task_data.get("task_id", "unknown")
    payload = task_data.get("payload", "")

    context.log.info(f"Обработка задачи {task_id}: {payload}")

    result = {
        "task_id": task_id,
        "status": "completed",
        "result": f"Processed: {payload.upper()}",
    }
    return result


@asset(group_name="queue_processing")
def publish_callback(process_task: dict, queue: QueueResource) -> dict:
    """
    Callback: публикует результат обработки обратно в очередь.
    Downstream consumers могут забрать результат.
    """
    callback = {
        "task_id": process_task["task_id"],
        "status": process_task["status"],
        "result": process_task["result"],
        "callback_sent": True,
    }
    queue.publish_result(callback)
    return callback


# ---------------------------------------------------------------------------
# Job
# ---------------------------------------------------------------------------

queue_processing_job = define_asset_job(
    name="queue_processing_job",
    selection=AssetSelection.groups("queue_processing"),
)


# ---------------------------------------------------------------------------
# Sensor: опрос очереди → RunRequest
# ---------------------------------------------------------------------------

@sensor(
    job=queue_processing_job,
    minimum_interval_seconds=10,
    description="Опрашивает incoming_tasks и создаёт RunRequest при появлении сообщения.",
)
def queue_sensor(context: SensorEvaluationContext):
    """
    Sensor проверяет mock-очередь. Если есть сообщение — создаёт RunRequest
    с конфигурацией, передавая данные задачи в asset.

    В отличие от Airflow, где sensor занимает рабочий слот,
    Dagster sensor — лёгкая функция, вызываемая периодически демоном.
    """
    msg = message_queue.consume(INCOMING_TOPIC)
    if msg is None:
        yield SkipReason("Очередь пуста — пропускаем")
        return

    context.log.info(f"Получено сообщение из очереди: {msg}")

    yield RunRequest(
        run_key=f"task-{msg.get('task_id', 'unknown')}",
        run_config={
            "ops": {
                "process_task": {
                    "config": {
                        "task_id": msg.get("task_id", "unknown"),
                        "payload": msg.get("payload", ""),
                    }
                }
            }
        },
    )


# ---------------------------------------------------------------------------
# Definitions
# ---------------------------------------------------------------------------

defs = Definitions(
    assets=[process_task, publish_callback],
    jobs=[queue_processing_job],
    sensors=[queue_sensor],
    resources={
        "queue": QueueResource(topic=RESULTS_TOPIC),
    },
)
