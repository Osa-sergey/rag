"""
Тесты для Example 03: Sensors & Queues.

Демонстрирует:
  - Тестирование sensor-логики (build_sensor_context)
  - Mock-очередь: publish → sensor → RunRequest
  - Callback pattern: обработка → публикация результата
"""

from dagster import build_sensor_context

from dagster_examples.ex03_sensors_queues.definitions import (
    MockMessageQueue,
    queue_sensor,
    message_queue,
    INCOMING_TOPIC,
    RESULTS_TOPIC,
)


class TestMockMessageQueue:
    """Тесты mock-очереди."""

    def test_publish_consume(self):
        q = MockMessageQueue()
        q.publish("test", {"id": 1})
        q.publish("test", {"id": 2})
        assert q.size("test") == 2

        msg = q.consume("test")
        assert msg == {"id": 1}
        assert q.size("test") == 1

    def test_consume_empty(self):
        q = MockMessageQueue()
        assert q.consume("nonexistent") is None

    def test_peek(self):
        q = MockMessageQueue()
        q.publish("test", {"id": 1})
        assert q.peek("test") == {"id": 1}
        assert q.size("test") == 1  # peek не удаляет


class TestQueueSensor:
    """Тесты sensor'а — опрос очереди."""

    def setup_method(self):
        """Очищаем глобальную очередь перед каждым тестом."""
        message_queue._queues.clear()

    def test_skip_when_empty(self):
        """Sensor должен пропустить, если очередь пуста."""
        context = build_sensor_context()
        result = list(queue_sensor(context))
        assert len(result) == 1
        # SkipReason
        from dagster import SkipReason
        assert isinstance(result[0], SkipReason)

    def test_run_request_on_message(self):
        """Sensor должен создать RunRequest при появлении сообщения."""
        message_queue.publish(INCOMING_TOPIC, {
            "task_id": "task-42",
            "payload": "hello world",
        })

        context = build_sensor_context()
        result = list(queue_sensor(context))

        assert len(result) == 1
        from dagster import RunRequest
        assert isinstance(result[0], RunRequest)
        assert result[0].run_key == "task-task-42"

    def test_message_consumed(self):
        """После обработки сообщение должно быть удалено из очереди."""
        message_queue.publish(INCOMING_TOPIC, {
            "task_id": "task-99",
            "payload": "data",
        })

        context = build_sensor_context()
        list(queue_sensor(context))

        assert message_queue.size(INCOMING_TOPIC) == 0

    def test_multiple_messages(self):
        """Каждый вызов sensor'а обрабатывает ОДНО сообщение."""
        message_queue.publish(INCOMING_TOPIC, {"task_id": "1", "payload": "a"})
        message_queue.publish(INCOMING_TOPIC, {"task_id": "2", "payload": "b"})

        context = build_sensor_context()
        result = list(queue_sensor(context))
        assert len(result) == 1  # одно за раз

        assert message_queue.size(INCOMING_TOPIC) == 1  # второе осталось


class TestCallbackPattern:
    """Тест callback-паттерна через очередь."""

    def test_end_to_end_callback(self):
        """
        Полный цикл:
        1. Publish задачу в incoming
        2. Sensor забирает → RunRequest
        3. (имитируем обработку) → результат в results
        """
        # 1. Внешний сервис публикует задачу
        message_queue.publish(INCOMING_TOPIC, {
            "task_id": "callback-test",
            "payload": "process me",
        })

        # 2. Sensor забирает
        context = build_sensor_context()
        requests = list(queue_sensor(context))
        assert len(requests) == 1

        # 3. Имитируем callback (то, что делает publish_callback asset)
        message_queue.publish(RESULTS_TOPIC, {
            "task_id": "callback-test",
            "status": "completed",
            "result": "Processed: PROCESS ME",
        })

        # 4. Downstream consumer забирает результат
        result = message_queue.consume(RESULTS_TOPIC)
        assert result is not None
        assert result["status"] == "completed"
        assert "PROCESS ME" in result["result"]
