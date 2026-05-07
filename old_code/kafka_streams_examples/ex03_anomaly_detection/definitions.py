"""
Example 03 — Anomaly Detection: Sliding Window.

Демонстрирует:
  - app.Table() со статистикой ошибок
  - Sliding window logic для обнаружения аномалий
  - Alert + auto-pause при превышении порога

Сценарий: Pipeline Error Monitoring
  - Считаем ошибки по pipeline_id
  - Если >N ошибок за последние M минут → alert + pause
  - Reset при нормализации

Ключевая идея:
  В Faust нет встроенного hopping_window для Table,
  поэтому реализуем через timestamps + sliding logic.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import faust


# =========================================================================
# App
# =========================================================================

app = faust.App(
    "anomaly-detection",
    broker="kafka://localhost:9092",
    store="memory://",
)


# =========================================================================
# Models
# =========================================================================

class PipelineStatusEvent(faust.Record):
    """Статус выполнения pipeline."""
    pipeline_id: str
    status: str  # "success" | "error" | "timeout"
    error_message: str = ""
    timestamp: float = 0.0  # unix timestamp


class AnomalyAlert(faust.Record):
    """Алерт об аномалии."""
    pipeline_id: str
    error_count: int
    threshold: int
    action: str  # "alert" | "pause" | "resume"
    message: str = ""


class ErrorStats(faust.Record):
    """Статистика ошибок для pipeline."""
    error_timestamps: list = []  # list of unix timestamps
    total_errors: int = 0
    is_paused: bool = False


# =========================================================================
# Topics
# =========================================================================

status_topic = app.topic("pipeline.status", value_type=PipelineStatusEvent)
alerts_topic = app.topic("pipeline.alerts", value_type=AnomalyAlert)


# =========================================================================
# Tables
# =========================================================================

error_stats = app.Table("error-stats", default=ErrorStats)

# Config
ERROR_THRESHOLD = 5        # Порог ошибок
WINDOW_SECONDS = 300       # Окно: 5 минут


# =========================================================================
# Agents
# =========================================================================

@app.agent(status_topic, sink=[alerts_topic])
async def monitor_errors(stream):
    """
    Мониторинг ошибок с sliding window.

    Логика:
      1. При каждом event с status="error" → добавляем timestamp
      2. Удаляем timestamps старше 5 минут
      3. Если count > threshold → alert + pause
      4. При success → если was paused, можно resume
    """
    async for event in stream:
        pipeline_id = event.pipeline_id
        now = event.timestamp or datetime.now(timezone.utc).timestamp()

        # Получаем текущую статистику
        stats = error_stats.get(pipeline_id, ErrorStats())

        if event.status == "error":
            # Добавляем timestamp ошибки
            timestamps = list(stats.error_timestamps)
            timestamps.append(now)

            # Sliding window: оставляем только за последние N секунд
            cutoff = now - WINDOW_SECONDS
            timestamps = [t for t in timestamps if t > cutoff]

            stats = ErrorStats(
                error_timestamps=timestamps,
                total_errors=stats.total_errors + 1,
                is_paused=stats.is_paused,
            )
            error_stats[pipeline_id] = stats

            # Проверяем порог
            if len(timestamps) >= ERROR_THRESHOLD and not stats.is_paused:
                stats = ErrorStats(
                    error_timestamps=timestamps,
                    total_errors=stats.total_errors,
                    is_paused=True,
                )
                error_stats[pipeline_id] = stats

                yield AnomalyAlert(
                    pipeline_id=pipeline_id,
                    error_count=len(timestamps),
                    threshold=ERROR_THRESHOLD,
                    action="pause",
                    message=f"Pipeline {pipeline_id}: {len(timestamps)} errors "
                            f"in {WINDOW_SECONDS}s, pausing",
                )

        elif event.status == "success":
            # Success → можно resume если был paused
            if stats.is_paused:
                stats = ErrorStats(
                    error_timestamps=[],
                    total_errors=stats.total_errors,
                    is_paused=False,
                )
                error_stats[pipeline_id] = stats

                yield AnomalyAlert(
                    pipeline_id=pipeline_id,
                    error_count=0,
                    threshold=ERROR_THRESHOLD,
                    action="resume",
                    message=f"Pipeline {pipeline_id}: success received, resuming",
                )
