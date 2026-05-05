"""
Example 04 — Schedules & Partitions: гибкое планирование и партиционирование.

Демонстрирует:
  - @schedule — запуск job по cron-расписанию
  - DailyPartitionsDefinition — партиции по дням
  - StaticPartitionsDefinition — партиции по категориям/регионам
  - Несколько расписаний для одного job

В Airflow расписание жёстко привязано к DAG. В Dagster:
  - Структура графа и расписания — независимые концепции
  - Один job может иметь несколько расписаний
  - Partitions упрощают batch-processing с переигрыванием

Источник: https://habr.com/ru/articles/867132/
"""

from __future__ import annotations

from datetime import datetime

from dagster import (
    asset,
    define_asset_job,
    Definitions,
    DailyPartitionsDefinition,
    StaticPartitionsDefinition,
    ScheduleDefinition,
    schedule,
    RunRequest,
    RunConfig,
    AssetSelection,
)


# ---------------------------------------------------------------------------
# Partitions: разбиение данных на сегменты
# ---------------------------------------------------------------------------

# По дням — классический кейс для ETL
daily_partitions = DailyPartitionsDefinition(
    start_date="2024-01-01",
    end_date="2024-12-31",
)

# По регионам — статическое разбиение
region_partitions = StaticPartitionsDefinition(
    ["europe", "asia", "americas", "africa"]
)


# ---------------------------------------------------------------------------
# Partitioned Assets
# ---------------------------------------------------------------------------

@asset(
    group_name="daily_metrics",
    partitions_def=daily_partitions,
    description="Дневные метрики продаж (партиционировано по дню).",
)
def daily_sales(context) -> dict:
    """
    Материализуется для конкретной партиции (дня).
    В реальности — SQL-запрос с WHERE date = partition_key.
    """
    partition_date = context.partition_key
    context.log.info(f"Обработка данных за {partition_date}")

    # Mock данных
    return {
        "date": partition_date,
        "orders": 42,
        "revenue": 15000.0,
        "returns": 3,
    }


@asset(
    group_name="daily_metrics",
    partitions_def=daily_partitions,
    description="Дневной отчёт (downstream от daily_sales).",
)
def daily_report(context, daily_sales: dict) -> dict:
    """Формирует отчёт для конкретного дня."""
    return {
        "date": daily_sales["date"],
        "net_revenue": daily_sales["revenue"],
        "net_orders": daily_sales["orders"] - daily_sales["returns"],
        "generated_at": datetime.now().isoformat(),
    }


@asset(
    group_name="regional_data",
    partitions_def=region_partitions,
    description="Региональная сводка (партиционировано по региону).",
)
def regional_summary(context) -> dict:
    """
    StaticPartitions: данные обрабатываются для каждого региона отдельно.
    Можно переигрывать конкретный регион без запуска всего конвейера.
    """
    region = context.partition_key
    context.log.info(f"Обработка региона: {region}")

    mock_data = {
        "europe":   {"users": 5000, "revenue": 120000},
        "asia":     {"users": 8000, "revenue": 200000},
        "americas": {"users": 6000, "revenue": 150000},
        "africa":   {"users": 2000, "revenue": 40000},
    }
    data = mock_data.get(region, {"users": 0, "revenue": 0})
    return {"region": region, **data}


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------

daily_metrics_job = define_asset_job(
    name="daily_metrics_job",
    selection=AssetSelection.groups("daily_metrics"),
    partitions_def=daily_partitions,
)

regional_data_job = define_asset_job(
    name="regional_data_job",
    selection=AssetSelection.groups("regional_data"),
    partitions_def=region_partitions,
)


# ---------------------------------------------------------------------------
# Schedules: гибкое планирование
# ---------------------------------------------------------------------------

# Простое расписание через ScheduleDefinition
daily_schedule = ScheduleDefinition(
    job=daily_metrics_job,
    cron_schedule="0 3 * * *",  # Каждый день в 3:00
    description="Ежедневный запуск метрик в 3:00 UTC",
)


# Программное расписание через декоратор
@schedule(
    job=regional_data_job,
    cron_schedule="0 6 * * 1",  # Каждый понедельник в 6:00
    description="Еженедельный запуск региональных отчётов (все регионы).",
)
def weekly_regional_schedule(context):
    """
    Программное расписание: для каждого региона создаётся отдельный RunRequest.
    Все 4 запуска стартуют по одному расписанию.
    """
    for region in ["europe", "asia", "americas", "africa"]:
        yield RunRequest(
            run_key=f"region-{region}-{context.scheduled_execution_time.isoformat()}",
            partition_key=region,
        )


# ---------------------------------------------------------------------------
# Definitions
# ---------------------------------------------------------------------------

defs = Definitions(
    assets=[daily_sales, daily_report, regional_summary],
    jobs=[daily_metrics_job, regional_data_job],
    schedules=[daily_schedule, weekly_regional_schedule],
)
