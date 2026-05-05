"""
Example 05 — Habit Detection: Temporal Pattern Mining.

Демонстрирует:
  - Группировка событий по пользователю
  - Накопление истории в Table
  - Pattern matching: обнаружение повторяющихся действий
  - Генерация Habit entity для графа знаний

Сценарий: User Activity → Habits
  Пользователь запускает "daily_report" каждый понедельник в 9:00.
  Система обнаруживает паттерн → создаёт Habit entity.
  Habit можно использовать для рекомендаций (nrag EP-ST-07).

Ключевая идея:
  Temporal aggregation = накопление событий c timestamps
  и анализ регулярности паттернов.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

import faust


# =========================================================================
# App
# =========================================================================

app = faust.App(
    "habit-detection",
    broker="kafka://localhost:9092",
    store="memory://",
)


# =========================================================================
# Models
# =========================================================================

class UserAction(faust.Record):
    """Действие пользователя."""
    user_id: str
    action: str        # "run_pipeline:daily_report", "open_dashboard", etc.
    timestamp: float   # unix timestamp


class DetectedHabit(faust.Record):
    """Обнаруженная привычка."""
    user_id: str
    action: str
    occurrences: int
    confidence: float         # 0.0–1.0
    pattern_description: str  # "weekdays at 9:00", "every Monday"
    day_of_week_mode: int     # Самый частый день (0=Mon, 6=Sun)
    hour_mode: int            # Самый частый час


class UserActionHistory(faust.Record):
    """История действий пользователя (in Table)."""
    actions: list = []  # list of (action, timestamp)
    habit_detected: dict = {}  # action → DetectedHabit


# =========================================================================
# Topics
# =========================================================================

actions_topic = app.topic("user.actions", value_type=UserAction)
habits_topic = app.topic("user.habits", value_type=DetectedHabit)


# =========================================================================
# Tables
# =========================================================================

user_history = app.Table("user-history", default=UserActionHistory)

# Config
MIN_OCCURRENCES = 3     # Минимум повторений для habit
CONFIDENCE_THRESHOLD = 0.6


# =========================================================================
# Logic
# =========================================================================

def detect_pattern(action: str, timestamps: list[float]) -> DetectedHabit | None:
    """
    Анализ паттерна из списка timestamps.

    Ищет регулярность по:
    - Дню недели (0–6)
    - Часу (0–23)
    """
    if len(timestamps) < MIN_OCCURRENCES:
        return None

    dts = [datetime.fromtimestamp(ts, tz=timezone.utc) for ts in timestamps]

    # Частотный анализ по дням недели
    day_counter = Counter(dt.weekday() for dt in dts)
    hour_counter = Counter(dt.hour for dt in dts)

    most_common_day, day_count = day_counter.most_common(1)[0]
    most_common_hour, hour_count = hour_counter.most_common(1)[0]

    # Confidence: какая доля событий попала в "типичный" день+час
    day_confidence = day_count / len(dts)
    hour_confidence = hour_count / len(dts)
    overall_confidence = (day_confidence + hour_confidence) / 2

    if overall_confidence < CONFIDENCE_THRESHOLD:
        return None

    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    pattern = f"{day_names[most_common_day]} at {most_common_hour}:00"

    return DetectedHabit(
        user_id="",  # заполнится в agent
        action=action,
        occurrences=len(timestamps),
        confidence=round(overall_confidence, 2),
        pattern_description=pattern,
        day_of_week_mode=most_common_day,
        hour_mode=most_common_hour,
    )


# =========================================================================
# Agents
# =========================================================================

@app.agent(actions_topic, sink=[habits_topic])
async def detect_habits(stream):
    """
    Обнаружение привычек из потока действий.

    1. Накапливаем историю в Table
    2. Группируем по action
    3. Ищем паттерн (день + час)
    4. Если confidence > threshold → yield Habit
    """
    async for action_event in stream.group_by(UserAction.user_id):
        user_id = action_event.user_id

        # Обновляем историю
        history = user_history.get(user_id, UserActionHistory())
        actions = list(history.actions)
        actions.append((action_event.action, action_event.timestamp))

        # Limit history size (keep last 100)
        if len(actions) > 100:
            actions = actions[-100:]

        user_history[user_id] = UserActionHistory(
            actions=actions,
            habit_detected=history.habit_detected,
        )

        # Группируем timestamps по action
        action_timestamps: dict[str, list] = {}
        for act, ts in actions:
            action_timestamps.setdefault(act, []).append(ts)

        # Проверяем каждый action на паттерн
        for act, timestamps in action_timestamps.items():
            habit = detect_pattern(act, timestamps)
            if habit and act not in history.habit_detected:
                habit = DetectedHabit(
                    user_id=user_id,
                    action=habit.action,
                    occurrences=habit.occurrences,
                    confidence=habit.confidence,
                    pattern_description=habit.pattern_description,
                    day_of_week_mode=habit.day_of_week_mode,
                    hour_mode=habit.hour_mode,
                )

                # Запоминаем что habit обнаружен
                detected = dict(history.habit_detected)
                detected[act] = True
                user_history[user_id] = UserActionHistory(
                    actions=actions,
                    habit_detected=detected,
                )

                yield habit
