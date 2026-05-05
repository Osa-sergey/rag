"""Kafka → Temporal: signal-with-start с idempotency через ключ сообщения.

Идея:
- Каждое сообщение в Kafka имеет ``key`` (например, user_id или order_id).
- Используем ``workflow_id = f"{topic}-{key}"`` — за счёт уникальности ID
  Temporal сам справляется с дублированием (повтор signal-with-start
  только пошлёт signal, не создаст второй workflow).
- Если consumer перезапустился и переотправил сообщение — отработает идемпотентно.

Этот файл — скелет; реальный consumer запускается через aiokafka/confluent-kafka.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import timedelta

from temporalio import workflow
from temporalio.client import Client


@dataclass
class KafkaMessage:
    topic: str
    key: str
    value: bytes


@workflow.defn
class UserActivityWorkflow:
    def __init__(self) -> None:
        self.events: list[dict] = []

    @workflow.signal
    def on_event(self, event: dict) -> None:
        self.events.append(event)

    @workflow.run
    async def run(self) -> list[dict]:
        try:
            await workflow.wait_condition(
                lambda: len(self.events) >= 100,
                timeout=timedelta(hours=1),
            )
        except asyncio.TimeoutError:
            pass
        # ... отправка events куда-то ещё ...
        return self.events


async def handle_kafka_message(client: Client, msg: KafkaMessage) -> None:
    """Идемпотентная обработка одного сообщения Kafka."""
    workflow_id = f"{msg.topic}-{msg.key}"
    event = json.loads(msg.value.decode())

    # signal_with_start: создаст workflow, если ещё нет, и пошлёт signal в любом случае.
    await client.start_workflow(
        UserActivityWorkflow.run,
        id=workflow_id,
        task_queue="user-activity-tq",
        execution_timeout=timedelta(hours=2),
        start_signal="on_event",
        start_signal_args=[event],
    )


# Псевдо-цикл потребителя (показательный — без реального aiokafka).
async def consumer_loop(client: Client) -> None:  # pragma: no cover
    incoming: asyncio.Queue[KafkaMessage] = asyncio.Queue()
    while True:
        msg = await incoming.get()
        try:
            await handle_kafka_message(client, msg)
        except Exception as exc:
            # Здесь — DLQ / retry-topic, в зависимости от политики.
            print(f"failed to handle {msg.key}: {exc}")
