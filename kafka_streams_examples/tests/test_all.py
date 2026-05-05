"""
Тесты для Kafka Streams Examples.

Все тесты используют faust agent.test_context() + store='memory://'
для in-memory тестирования без Kafka broker.
"""

import pytest

from kafka_streams_examples.ex01_smart_triggers.definitions import (
    app as app_ex01,
    ArticleEvent,
    per_source_counter,
    source_counts,
)
from kafka_streams_examples.ex02_stream_enrichment.definitions import (
    app as app_ex02,
    UserProfile,
    PipelineRequest,
    update_profiles,
    enrich_and_route,
    user_profiles,
)
from kafka_streams_examples.ex03_anomaly_detection.definitions import (
    app as app_ex03,
    PipelineStatusEvent,
    monitor_errors,
    error_stats,
    ERROR_THRESHOLD,
)
from kafka_streams_examples.ex04_fan_in.definitions import (
    app as app_ex04,
    PipelineResult,
    DialogExpectation,
    register_expectations,
    aggregate_results,
    dialog_expectations,
    dialog_results,
)
from kafka_streams_examples.ex05_habit_detection.definitions import (
    detect_pattern,
)
from kafka_streams_examples.ex06_feedback_loop.definitions import (
    app as app_ex06,
    FeedbackEvent,
    process_feedback,
    pipeline_scores,
    KILL_THRESHOLD,
)

import asyncio
from datetime import datetime, timezone


# =========================================================================
# Example 01: Smart Triggers
# =========================================================================

class TestSmartTriggers:
    """Тесты windowed batching."""

    @pytest.mark.asyncio
    async def test_per_source_counter(self):
        """Подсчёт статей по источнику."""
        async with per_source_counter.test_context() as agent:
            await agent.put(ArticleEvent(url="http://a.com", source="habr"))
            await agent.put(ArticleEvent(url="http://b.com", source="habr"))
            await agent.put(ArticleEvent(url="http://c.com", source="arxiv"))

            assert source_counts["habr"] >= 2
            assert source_counts["arxiv"] >= 1


# =========================================================================
# Example 02: Stream Enrichment
# =========================================================================

class TestStreamEnrichment:
    """Тесты stream-table join."""

    @pytest.mark.asyncio
    async def test_profile_update(self):
        """Обновление Table с профилями."""
        async with update_profiles.test_context() as agent:
            await agent.put(UserProfile(
                user_id="user-1", name="Alice", role="editor",
            ))
            profile = user_profiles.get("user-1")
            assert profile is not None
            assert profile.name == "Alice"
            assert profile.role == "editor"


# =========================================================================
# Example 03: Anomaly Detection
# =========================================================================

class TestAnomalyDetection:
    """Тесты мониторинга ошибок."""

    @pytest.mark.asyncio
    async def test_error_accumulation(self):
        """Ошибки накапливаются в Table."""
        now = datetime.now(timezone.utc).timestamp()

        async with monitor_errors.test_context() as agent:
            for i in range(3):
                await agent.put(PipelineStatusEvent(
                    pipeline_id="pipe-1",
                    status="error",
                    error_message=f"Error {i}",
                    timestamp=now + i,
                ))

            stats = error_stats.get("pipe-1")
            assert stats is not None
            assert stats.total_errors == 3

    @pytest.mark.asyncio
    async def test_pause_on_threshold(self):
        """Pipeline паузится при превышении порога ошибок."""
        now = datetime.now(timezone.utc).timestamp()

        async with monitor_errors.test_context() as agent:
            for i in range(ERROR_THRESHOLD + 1):
                await agent.put(PipelineStatusEvent(
                    pipeline_id="pipe-2",
                    status="error",
                    timestamp=now + i,
                ))

            stats = error_stats.get("pipe-2")
            assert stats is not None
            assert stats.is_paused is True

    @pytest.mark.asyncio
    async def test_resume_on_success(self):
        """Pipeline возобновляется после success."""
        now = datetime.now(timezone.utc).timestamp()

        async with monitor_errors.test_context() as agent:
            # Trigger pause
            for i in range(ERROR_THRESHOLD + 1):
                await agent.put(PipelineStatusEvent(
                    pipeline_id="pipe-3",
                    status="error",
                    timestamp=now + i,
                ))

            # Success → resume
            await agent.put(PipelineStatusEvent(
                pipeline_id="pipe-3",
                status="success",
                timestamp=now + 100,
            ))

            stats = error_stats.get("pipe-3")
            assert stats is not None
            assert stats.is_paused is False


# =========================================================================
# Example 04: Fan-In
# =========================================================================

class TestFanIn:
    """Тесты fan-in aggregation."""

    @pytest.mark.asyncio
    async def test_register_expectations(self):
        """Регистрация ожиданий."""
        async with register_expectations.test_context() as agent:
            await agent.put(DialogExpectation(
                dialog_id="d1", expected_count=3,
            ))
            assert dialog_expectations["d1"] == 3


# =========================================================================
# Example 05: Habit Detection (pure logic)
# =========================================================================

class TestHabitDetection:
    """Тесты обнаружения паттернов (чистая логика)."""

    def test_detect_pattern_monday_morning(self):
        """Обнаруживает паттерн: понедельник утром."""
        # 3 понедельника в 9:00 UTC
        timestamps = [
            datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc).timestamp(),  # Mon
            datetime(2026, 4, 6, 9, 0, tzinfo=timezone.utc).timestamp(),   # Mon
            datetime(2026, 4, 13, 9, 0, tzinfo=timezone.utc).timestamp(),  # Mon
        ]
        habit = detect_pattern("daily_report", timestamps)
        assert habit is not None
        assert habit.day_of_week_mode == 0  # Monday
        assert habit.hour_mode == 9
        assert habit.confidence >= 0.6

    def test_no_pattern_random(self):
        """Нет паттерна в случайных данных."""
        timestamps = [
            datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc).timestamp(),   # Mon 9
            datetime(2026, 4, 1, 15, 0, tzinfo=timezone.utc).timestamp(),   # Wed 15
            datetime(2026, 4, 5, 22, 0, tzinfo=timezone.utc).timestamp(),   # Sun 22
        ]
        habit = detect_pattern("random_action", timestamps)
        # With 3 events on 3 different days at 3 different hours,
        # confidence should be low → might return None
        if habit:
            assert habit.confidence < 0.8

    def test_too_few_events(self):
        """Менее 3 событий → нет habit."""
        timestamps = [
            datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc).timestamp(),
        ]
        habit = detect_pattern("rare_action", timestamps)
        assert habit is None


# =========================================================================
# Example 06: Feedback Loop
# =========================================================================

class TestFeedbackLoop:
    """Тесты online scoring и kill-switch."""

    @pytest.mark.asyncio
    async def test_positive_feedback(self):
        """Положительный feedback увеличивает score."""
        async with process_feedback.test_context() as agent:
            await agent.put(FeedbackEvent(
                user_id="u1", pipeline_id="p1", score=1,
            ))
            await agent.put(FeedbackEvent(
                user_id="u2", pipeline_id="p1", score=1,
            ))

            score = pipeline_scores.get("p1")
            assert score is not None
            assert score.total_score == 2
            assert score.positive_count == 2

    @pytest.mark.asyncio
    async def test_kill_switch(self):
        """Pipeline отключается при score < threshold."""
        async with process_feedback.test_context() as agent:
            # Шлём достаточно negative чтобы достичь kill threshold
            for i in range(abs(KILL_THRESHOLD) + 1):
                await agent.put(FeedbackEvent(
                    user_id=f"u{i}", pipeline_id="p-bad", score=-1,
                ))

            score = pipeline_scores.get("p-bad")
            assert score is not None
            assert score.is_disabled is True
            assert score.total_score <= KILL_THRESHOLD

    @pytest.mark.asyncio
    async def test_recovery(self):
        """Pipeline восстанавливается при улучшении score."""
        async with process_feedback.test_context() as agent:
            # Kill
            for i in range(abs(KILL_THRESHOLD) + 1):
                await agent.put(FeedbackEvent(
                    user_id=f"u{i}", pipeline_id="p-recover", score=-1,
                ))

            # Recovery: много positive
            for i in range(abs(KILL_THRESHOLD) + 3):
                await agent.put(FeedbackEvent(
                    user_id=f"u{i}", pipeline_id="p-recover", score=1,
                ))

            score = pipeline_scores.get("p-recover")
            assert score is not None
            assert score.is_disabled is False
            assert score.total_score > KILL_THRESHOLD
