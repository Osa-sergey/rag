"""
Тесты для Example 04: Schedules & Partitions.

Демонстрирует:
  - Тестирование partitioned assets с конкретной partition_key
  - Проверка schedule: генерация RunRequest
  - Программное расписание: по всем регионам
"""

from dagster import (
    build_asset_context,
    materialize,
    build_schedule_context,
)

from dagster_examples.ex04_schedules_partitions.definitions import (
    daily_sales,
    daily_report,
    regional_summary,
    daily_partitions,
    region_partitions,
    weekly_regional_schedule,
)


class TestDailySales:
    """Тест partitioned asset по дням."""

    def test_materialize_single_partition(self):
        """Материализация для конкретного дня."""
        result = materialize(
            [daily_sales],
            partition_key="2024-03-15",
        )
        assert result.success
        output = result.output_for_node("daily_sales")
        assert output["date"] == "2024-03-15"
        assert "orders" in output
        assert "revenue" in output

    def test_partition_definition(self):
        """Проверка определения партиций."""
        keys = daily_partitions.get_partition_keys()
        assert "2024-01-01" in keys
        assert "2024-12-30" in keys


class TestDailyReport:
    """Тест downstream partitioned asset."""

    def test_materialize_with_upstream(self):
        result = materialize(
            [daily_sales, daily_report],
            partition_key="2024-06-01",
        )
        assert result.success
        report = result.output_for_node("daily_report")
        assert report["date"] == "2024-06-01"
        assert "net_revenue" in report

    def test_logic_directly(self):
        sales = {"date": "2024-01-01", "revenue": 10000, "orders": 50, "returns": 5}
        context = build_asset_context(partition_key="2024-01-01")
        report = daily_report(context, sales)
        assert report["net_orders"] == 45


class TestRegionalSummary:
    """Тест статических партиций по регионам."""

    def test_each_region(self):
        """Материализация для каждого региона отдельно."""
        for region in ["europe", "asia", "americas", "africa"]:
            result = materialize(
                [regional_summary],
                partition_key=region,
            )
            assert result.success
            output = result.output_for_node("regional_summary")
            assert output["region"] == region
            assert "users" in output

    def test_partition_keys(self):
        keys = region_partitions.get_partition_keys()
        assert set(keys) == {"europe", "asia", "americas", "africa"}


class TestWeeklyRegionalSchedule:
    """Тест программного расписания."""

    def test_generates_run_requests_for_all_regions(self):
        """Schedule должен создать RunRequest для каждого из 4 регионов."""
        from datetime import datetime
        context = build_schedule_context(
            scheduled_execution_time=datetime(2024, 3, 4, 6, 0)  # Monday
        )
        requests = list(weekly_regional_schedule(context))
        assert len(requests) == 4

        regions_in_requests = {r.partition_key for r in requests}
        assert regions_in_requests == {"europe", "asia", "americas", "africa"}
