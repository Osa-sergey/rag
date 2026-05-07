"""
Example 01 — Assets & Jobs: функциональная обработка данных.

Демонстрирует ключевые концепции Dagster:
  - Software-defined Assets (@asset)
  - Типизированные зависимости данных между assets
  - Автоматическое построение графа вычислений
  - Asset Groups для логической группировки
  - Материализация in-memory (без инфраструктуры)

В отличие от Airflow, где DAG — просто набор задач с зависимостями выполнения,
Dagster моделирует зависимости ДАННЫХ: каждый asset явно объявляет свои входы
и выходы, что исключает рассогласование между графом исполнения и графом данных.

Источник: https://habr.com/ru/articles/867132/
"""

from dagster import (
    asset,
    AssetExecutionContext,
    Definitions,
    define_asset_job,
    AssetSelection,
    MaterializeResult,
    MetadataValue,
)


# ---------------------------------------------------------------------------
# Assets: граф зависимостей данных
# ---------------------------------------------------------------------------

@asset(
    group_name="etl_pipeline",
    description="Извлекает сырые данные из источника (мок).",
)
def raw_orders() -> list[dict]:
    """
    Аналог extract-шага в ETL.
    В реальном мире — запрос к API или чтение из БД.
    В Dagster это – первый asset без upstream-зависимостей.
    """
    return [
        {"id": 1, "product": "Laptop",  "amount": 1200, "status": "completed"},
        {"id": 2, "product": "Mouse",   "amount": 25,   "status": "completed"},
        {"id": 3, "product": "Monitor", "amount": 450,  "status": "pending"},
        {"id": 4, "product": "Keyboard","amount": 75,   "status": "completed"},
        {"id": 5, "product": "Headset", "amount": 150,  "status": "cancelled"},
    ]


@asset(
    group_name="etl_pipeline",
    description="Фильтрует и очищает заказы. Оставляет только completed.",
)
def cleaned_orders(raw_orders: list[dict]) -> list[dict]:
    """
    Типизированная зависимость: Dagster знает, что cleaned_orders
    зависит от raw_orders, и автоматически строит граф.
    В Airflow вам пришлось бы указать зависимость дважды:
    явно (через DAG) и неявно (в коде задачи).
    """
    return [order for order in raw_orders if order["status"] == "completed"]


@asset(
    group_name="etl_pipeline",
    description="Агрегированный отчёт: общая выручка и средний чек.",
)
def revenue_report(cleaned_orders: list[dict]) -> dict:
    """
    Downstream asset — зависит от cleaned_orders.
    Возвращает агрегированные метрики.
    """
    total = sum(o["amount"] for o in cleaned_orders)
    count = len(cleaned_orders)
    return {
        "total_revenue": total,
        "order_count": count,
        "average_order": round(total / count, 2) if count else 0,
    }


@asset(
    group_name="etl_pipeline",
    description="Топ-продукты по выручке.",
)
def top_products(cleaned_orders: list[dict]) -> list[dict]:
    """
    Ещё один downstream от cleaned_orders — формирует ветвление графа.
    Dagster автоматически понимает, что top_products и revenue_report
    могут выполняться параллельно после cleaned_orders.
    """
    sorted_orders = sorted(cleaned_orders, key=lambda o: o["amount"], reverse=True)
    return [{"product": o["product"], "amount": o["amount"]} for o in sorted_orders[:3]]


# ---------------------------------------------------------------------------
# Job: именованный набор assets для запуска
# ---------------------------------------------------------------------------

etl_job = define_asset_job(
    name="etl_pipeline_job",
    selection=AssetSelection.groups("etl_pipeline"),
    description="Запускает полный ETL-цикл: extract → clean → report/top.",
)


# ---------------------------------------------------------------------------
# Definitions: точка входа для Dagster
# ---------------------------------------------------------------------------

defs = Definitions(
    assets=[raw_orders, cleaned_orders, revenue_report, top_products],
    jobs=[etl_job],
)
