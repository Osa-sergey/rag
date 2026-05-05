"""
Example 05 — Metadata & Asset Catalog: структурированные метаданные.

Демонстрирует:
  - MaterializeResult с метаданными (row_count, schema, preview)
  - MetadataValue — разные типы (int, float, md, json, url)
  - AssetCheck — проверки качества данных (freshness, completeness)
  - Structured event log — основа мониторинга Dagster

В Airflow единственный способ получить информацию о выполнении — raw-логи.
В Dagster каждый asset публикует структурированные метаданные,
которые отображаются в UI (Dagit) и сохраняются в журнале событий.

Источник: https://habr.com/ru/articles/867132/
"""

from __future__ import annotations

from datetime import datetime, timedelta

from dagster import (
    asset,
    asset_check,
    AssetCheckResult,
    AssetCheckSeverity,
    Definitions,
    define_asset_job,
    AssetSelection,
    MaterializeResult,
    MetadataValue,
    Output,
)


# ---------------------------------------------------------------------------
# Assets с богатыми метаданными
# ---------------------------------------------------------------------------

@asset(
    group_name="data_catalog",
    description="Загружает данные о продуктах с метаданными.",
)
def products_table(context) -> Output[list[dict]]:
    """
    Публикует метаданные: количество строк, preview, schema.
    Эти данные отображаются в Dagit Asset Catalog.
    """
    data = [
        {"sku": "SKU001", "name": "Ноутбук",    "price": 75000, "category": "electronics"},
        {"sku": "SKU002", "name": "Мышь",        "price": 2000,  "category": "electronics"},
        {"sku": "SKU003", "name": "Для бега",    "price": 8000,  "category": "sport"},
        {"sku": "SKU004", "name": "Наушники",    "price": 12000, "category": "electronics"},
        {"sku": "SKU005", "name": "Клавиатура",  "price": 5000,  "category": "electronics"},
    ]

    # Формируем markdown-превью данных
    preview_md = "| SKU | Name | Price | Category |\n|-----|------|-------|----------|\n"
    for row in data:
        preview_md += f"| {row['sku']} | {row['name']} | {row['price']} | {row['category']} |\n"

    return Output(
        value=data,
        metadata={
            "row_count": MetadataValue.int(len(data)),
            "categories": MetadataValue.json(list({r["category"] for r in data})),
            "schema": MetadataValue.json({
                "sku": "string",
                "name": "string",
                "price": "integer",
                "category": "string",
            }),
            "preview": MetadataValue.md(preview_md),
            "source": MetadataValue.url("https://api.example.com/products"),
            "loaded_at": MetadataValue.text(datetime.now().isoformat()),
        },
    )


@asset(
    group_name="data_catalog",
    description="Агрегированная статистика по категориям.",
)
def category_stats(
    context,
    products_table: list[dict],
) -> Output[dict]:
    """
    Downstream asset с метаданными агрегации.
    Публикует средние цены, количество по категориям.
    """
    stats: dict[str, dict] = {}
    for p in products_table:
        cat = p["category"]
        if cat not in stats:
            stats[cat] = {"count": 0, "total_price": 0}
        stats[cat]["count"] += 1
        stats[cat]["total_price"] += p["price"]

    for cat in stats:
        stats[cat]["avg_price"] = round(stats[cat]["total_price"] / stats[cat]["count"], 2)

    # Markdown-таблица как метаданные
    stats_md = "| Category | Count | Avg Price |\n|----------|-------|-----------|\n"
    for cat, s in stats.items():
        stats_md += f"| {cat} | {s['count']} | {s['avg_price']} |\n"

    return Output(
        value=stats,
        metadata={
            "num_categories": MetadataValue.int(len(stats)),
            "stats_preview": MetadataValue.md(stats_md),
            "total_products": MetadataValue.int(len(products_table)),
        },
    )


@asset(
    group_name="data_catalog",
    description="Отчёт о ценах: мин, макс, медиана.",
)
def price_report(
    context,
    products_table: list[dict],
) -> Output[dict]:
    """Публикует числовые метаданные для отслеживания в Dagit."""
    prices = [p["price"] for p in products_table]
    prices.sort()

    report = {
        "min_price": min(prices),
        "max_price": max(prices),
        "median_price": prices[len(prices) // 2],
        "total_value": sum(prices),
    }

    return Output(
        value=report,
        metadata={
            "min_price": MetadataValue.float(float(report["min_price"])),
            "max_price": MetadataValue.float(float(report["max_price"])),
            "median_price": MetadataValue.float(float(report["median_price"])),
            "total_inventory_value": MetadataValue.int(report["total_value"]),
        },
    )


# ---------------------------------------------------------------------------
# Asset Checks: проверки качества данных
# ---------------------------------------------------------------------------

@asset_check(asset=products_table, description="Проверяет, что все SKU уникальны.")
def unique_skus_check(products_table: list[dict]) -> AssetCheckResult:
    skus = [p["sku"] for p in products_table]
    unique = len(set(skus)) == len(skus)
    return AssetCheckResult(
        passed=unique,
        severity=AssetCheckSeverity.ERROR,
        metadata={"total_skus": len(skus), "unique_skus": len(set(skus))},
    )


@asset_check(asset=products_table, description="Проверяет, что все цены положительные.")
def positive_prices_check(products_table: list[dict]) -> AssetCheckResult:
    negative = [p for p in products_table if p["price"] <= 0]
    return AssetCheckResult(
        passed=len(negative) == 0,
        severity=AssetCheckSeverity.WARN,
        metadata={"negative_count": len(negative)},
    )


# ---------------------------------------------------------------------------
# Job & Definitions
# ---------------------------------------------------------------------------

catalog_job = define_asset_job(
    name="catalog_job",
    selection=AssetSelection.groups("data_catalog"),
)

defs = Definitions(
    assets=[products_table, category_stats, price_report],
    asset_checks=[unique_skus_check, positive_prices_check],
    jobs=[catalog_job],
)
