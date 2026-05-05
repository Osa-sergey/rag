"""
Example 01 — Smart Triggers: Windowed Batching.

Демонстрирует:
  - app.agent() — stream processor
  - stream.take(max_count, within=timedelta) — windowed accumulation
  - app.Table() — stateful counter

Сценарий: Article Batch Trigger
  Вместо "1 статья → 1 запуск pipeline":
  "Накопить 5 статей за 10 мин → запустить batch pipeline"

Ключевая идея:
  take(N, within=T) ждёт до N событий ИЛИ T времени —
  что наступит раньше. Это позволяет группировать события
  и делать один batch-запуск вместо многих мелких.
"""

from __future__ import annotations

from datetime import timedelta
from dataclasses import dataclass, field

import faust


# =========================================================================
# Faust App
# =========================================================================

app = faust.App(
    "smart-triggers",
    broker="kafka://localhost:9092",  # Не используется в тестах
    store="memory://",               # In-memory store для тестов
)


# =========================================================================
# Models
# =========================================================================

class ArticleEvent(faust.Record):
    """Событие: новая статья обнаружена."""
    url: str
    source: str = "habr"
    title: str = ""


class BatchTriggerEvent(faust.Record):
    """Событие: batch trigger для pipeline."""
    urls: list
    count: int
    source: str = ""


# =========================================================================
# Topics
# =========================================================================

articles_topic = app.topic("articles.new", value_type=ArticleEvent)
batch_trigger_topic = app.topic("pipeline.trigger", value_type=BatchTriggerEvent)


# =========================================================================
# Stateful Table — счётчик по источникам
# =========================================================================

source_counts = app.Table("source-counts", default=int)


# =========================================================================
# Agents (Stream Processors)
# =========================================================================

@app.agent(articles_topic, sink=[batch_trigger_topic])
async def batch_article_trigger(stream):
    """
    Накапливает статьи и отправляет batch trigger.

    take(5, within=10 мин):
      - Ждёт до 5 статей ИЛИ 10 минут
      - Что наступит раньше → выпускает batch
    """
    async for batch in stream.take(5, within=timedelta(minutes=10)):
        urls = [article.url for article in batch]
        source = batch[0].source if batch else "unknown"

        # Обновляем stateful counter
        source_counts[source] += len(batch)

        # Генерируем batch trigger event
        yield BatchTriggerEvent(
            urls=urls,
            count=len(batch),
            source=source,
        )


@app.agent(articles_topic)
async def per_source_counter(stream):
    """
    Подсчёт статей по источнику в реальном времени.

    Каждое событие → инкремент в Table.
    Table хранится in-memory (или в RocksDB в production).
    """
    async for event in stream.group_by(ArticleEvent.source):
        source_counts[event.source] += 1
