"""
Тесты для Example 05: Metadata & Asset Catalog.

Демонстрирует:
  - Проверка метаданных в результатах материализации
  - Тестирование AssetCheck (quality checks)
  - Доступ к metadata через events
"""

from dagster import materialize

from dagster_examples.ex05_metadata_catalog.definitions import (
    products_table,
    category_stats,
    price_report,
    unique_skus_check,
    positive_prices_check,
)


class TestProductsTable:
    """Тест asset с метаданными."""

    def test_materialize(self):
        result = materialize([products_table])
        assert result.success

    def test_output_data(self):
        result = materialize([products_table])
        output = result.output_for_node("products_table")
        assert isinstance(output, list)
        assert len(output) == 5
        assert all("sku" in p for p in output)

    def test_metadata_present(self):
        """Проверяем, что метаданные присутствуют в events."""
        result = materialize([products_table])
        events = result.events_for_node("products_table")

        # Ищем событие с метаданными
        metadata_events = [
            e for e in events
            if e.event_type_value == "ASSET_MATERIALIZATION"
        ]
        assert len(metadata_events) > 0

        # Метаданные доступны через step_materialization_data
        mat_data = metadata_events[0].step_materialization_data
        materialization = mat_data.materialization
        metadata_keys = set(materialization.metadata.keys())
        assert "row_count" in metadata_keys
        assert "schema" in metadata_keys
        assert "preview" in metadata_keys


class TestCategoryStats:
    """Тест агрегации по категориям."""

    def test_materialize(self):
        result = materialize([products_table, category_stats])
        assert result.success

    def test_logic(self):
        test_data = [
            {"sku": "1", "name": "A", "price": 100, "category": "x"},
            {"sku": "2", "name": "B", "price": 200, "category": "x"},
            {"sku": "3", "name": "C", "price": 300, "category": "y"},
        ]
        from dagster import build_asset_context
        context = build_asset_context()
        # Прямой вызов
        from dagster import Output
        result = category_stats(context, test_data)
        # Output unwrap
        stats = result.value if isinstance(result, Output) else result
        assert "x" in stats
        assert stats["x"]["count"] == 2
        assert stats["x"]["avg_price"] == 150.0


class TestPriceReport:
    """Тест отчёта о ценах."""

    def test_materialize(self):
        result = materialize([products_table, price_report])
        assert result.success

    def test_price_calculations(self):
        from dagster import build_asset_context
        context = build_asset_context()
        test_data = [
            {"sku": "1", "price": 100},
            {"sku": "2", "price": 500},
            {"sku": "3", "price": 300},
        ]
        from dagster import Output
        result = price_report(context, test_data)
        report = result.value if isinstance(result, Output) else result
        assert report["min_price"] == 100
        assert report["max_price"] == 500


class TestAssetChecks:
    """Тесты проверок качества данных."""

    def test_unique_skus_pass(self):
        data = [{"sku": "A"}, {"sku": "B"}, {"sku": "C"}]
        result = unique_skus_check(data)
        assert result.passed

    def test_unique_skus_fail(self):
        data = [{"sku": "A"}, {"sku": "A"}, {"sku": "C"}]
        result = unique_skus_check(data)
        assert not result.passed

    def test_positive_prices_pass(self):
        data = [{"price": 100}, {"price": 50}]
        result = positive_prices_check(data)
        assert result.passed

    def test_positive_prices_fail(self):
        data = [{"price": 100}, {"price": -10}]
        result = positive_prices_check(data)
        assert not result.passed


class TestFullCatalogPipeline:
    """Интеграционный тест всего каталога."""

    def test_all_assets(self):
        result = materialize([products_table, category_stats, price_report])
        assert result.success

        # Проверяем выходные данные
        products = result.output_for_node("products_table")
        stats = result.output_for_node("category_stats")
        prices = result.output_for_node("price_report")

        assert len(products) == 5
        assert "electronics" in stats
        assert prices["min_price"] > 0
