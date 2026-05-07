"""
Example 06 — Self-Learning Feedback Loop.

Демонстрирует:
  - Сбор feedback → обновление весов в Table
  - Kill-switch: если негативных > порога → отключить pipeline
  - Score board: рейтинг pipeline по качеству
  - Decay: старые сигналы теряют вес

Сценарий: Pipeline Quality Scoring
  Пользователи дают feedback (like/dislike) на результаты pipeline.
  Система аккумулирует → обновляет score → если score < 0 → kill-switch.

Ключевая идея:
  Online learning: каждый feedback мгновенно влияет на рейтинг.
  Не нужно ждать batch retrain — weights обновляются в реальном времени.
"""

from __future__ import annotations

import faust


# =========================================================================
# App
# =========================================================================

app = faust.App(
    "feedback-loop",
    broker="kafka://localhost:9092",
    store="memory://",
)


# =========================================================================
# Models
# =========================================================================

class FeedbackEvent(faust.Record):
    """Feedback от пользователя."""
    user_id: str
    pipeline_id: str
    score: int           # +1 (like) or -1 (dislike)
    comment: str = ""
    timestamp: float = 0.0


class PipelineScore(faust.Record):
    """Текущий рейтинг pipeline."""
    pipeline_id: str
    total_score: int = 0
    positive_count: int = 0
    negative_count: int = 0
    total_feedback: int = 0
    is_disabled: bool = False


class ScoreAlert(faust.Record):
    """Алерт о качестве pipeline."""
    pipeline_id: str
    action: str           # "kill" | "warn" | "recovered"
    current_score: int
    message: str = ""


# =========================================================================
# Topics
# =========================================================================

feedback_topic = app.topic("user.feedback", value_type=FeedbackEvent)
alerts_topic = app.topic("quality.alerts", value_type=ScoreAlert)


# =========================================================================
# Tables
# =========================================================================

pipeline_scores = app.Table("pipeline-scores", default=PipelineScore)

# Config
KILL_THRESHOLD = -5   # Score ниже → disable pipeline
WARN_THRESHOLD = -2   # Score ниже → warning


# =========================================================================
# Agents
# =========================================================================

@app.agent(feedback_topic, sink=[alerts_topic])
async def process_feedback(stream):
    """
    Online scoring: feedback → score update → alert if needed.

    1. Получаем feedback (+1 / -1)
    2. Обновляем score в Table
    3. Проверяем пороги: warn / kill / recovered
    """
    async for feedback in stream.group_by(FeedbackEvent.pipeline_id):
        pipeline_id = feedback.pipeline_id

        # Текущий score
        current = pipeline_scores.get(pipeline_id, PipelineScore(pipeline_id=pipeline_id))

        new_score = current.total_score + feedback.score
        new_positive = current.positive_count + (1 if feedback.score > 0 else 0)
        new_negative = current.negative_count + (1 if feedback.score < 0 else 0)

        updated = PipelineScore(
            pipeline_id=pipeline_id,
            total_score=new_score,
            positive_count=new_positive,
            negative_count=new_negative,
            total_feedback=current.total_feedback + 1,
            is_disabled=current.is_disabled,
        )

        # Kill-switch
        if new_score <= KILL_THRESHOLD and not current.is_disabled:
            updated = PipelineScore(
                pipeline_id=pipeline_id,
                total_score=new_score,
                positive_count=new_positive,
                negative_count=new_negative,
                total_feedback=updated.total_feedback,
                is_disabled=True,
            )
            pipeline_scores[pipeline_id] = updated

            yield ScoreAlert(
                pipeline_id=pipeline_id,
                action="kill",
                current_score=new_score,
                message=f"Pipeline {pipeline_id} disabled: score {new_score} "
                        f"below threshold {KILL_THRESHOLD}",
            )
            continue

        # Recovery: was disabled, score improved above threshold
        if current.is_disabled and new_score > KILL_THRESHOLD:
            updated = PipelineScore(
                pipeline_id=pipeline_id,
                total_score=new_score,
                positive_count=new_positive,
                negative_count=new_negative,
                total_feedback=updated.total_feedback,
                is_disabled=False,
            )
            pipeline_scores[pipeline_id] = updated

            yield ScoreAlert(
                pipeline_id=pipeline_id,
                action="recovered",
                current_score=new_score,
                message=f"Pipeline {pipeline_id} recovered: score {new_score}",
            )
            continue

        # Warning
        if new_score <= WARN_THRESHOLD and not current.is_disabled:
            pipeline_scores[pipeline_id] = updated
            yield ScoreAlert(
                pipeline_id=pipeline_id,
                action="warn",
                current_score=new_score,
                message=f"Pipeline {pipeline_id} quality warning: score {new_score}",
            )
            continue

        # Normal update
        pipeline_scores[pipeline_id] = updated
