"""
Тесты для Example 01: Assets & Jobs.

Демонстрирует, как Dagster позволяет тестировать assets in-memory,
без инфраструктуры (ни БД, ни scheduler, ни daemon).
"""

from dagster import materialize

from dagster_examples.ex01_assets_and_jobs.definitions import (
    raw_orders,
    cleaned_orders,
    revenue_report,
    top_products,
)


class TestRawOrders:
    """Тест первого (root) asset."""

    def test_returns_list(self):
        result = materialize([raw_orders])
        assert result.success

    def test_data_structure(self):
        """Прямой вызов функции — Dagster позволяет тестировать как обычную функцию."""
        data = raw_orders()
        assert isinstance(data, list)
        assert len(data) == 5
        assert all("id" in order for order in data)


class TestCleanedOrders:
    """Тест фильтрации: only completed orders."""

    def test_filters_completed(self):
        result = materialize([raw_orders, cleaned_orders])
        assert result.success

    def test_logic_directly(self):
        test_data = [
            {"id": 1, "status": "completed", "amount": 100},
            {"id": 2, "status": "pending", "amount": 200},
            {"id": 3, "status": "cancelled", "amount": 50},
        ]
        filtered = cleaned_orders(test_data)
        assert len(filtered) == 1
        assert filtered[0]["id"] == 1


class TestRevenueReport:
    """Тест агрегации."""

    def test_full_pipeline(self):
        result = materialize([raw_orders, cleaned_orders, revenue_report])
        assert result.success

    def test_aggregation_logic(self):
        orders = [
            {"amount": 100, "status": "completed"},
            {"amount": 200, "status": "completed"},
        ]
        report = revenue_report(orders)
        assert report["total_revenue"] == 300
        assert report["order_count"] == 2
        assert report["average_order"] == 150.0


class TestTopProducts:
    """Тест ранжирования по выручке."""

    def test_materialize(self):
        result = materialize([raw_orders, cleaned_orders, top_products])
        assert result.success

    def test_top_sorting(self):
        orders = [
            {"product": "A", "amount": 50, "status": "completed"},
            {"product": "B", "amount": 300, "status": "completed"},
            {"product": "C", "amount": 100, "status": "completed"},
            {"product": "D", "amount": 10, "status": "completed"},
        ]
        result = top_products(orders)
        assert len(result) == 3
        assert result[0]["product"] == "B"
        assert result[1]["product"] == "C"


class TestFullPipeline:
    """Интеграционный тест: все assets вместе."""

    def test_materialize_all(self):
        result = materialize(
            [raw_orders, cleaned_orders, revenue_report, top_products]
        )
        assert result.success
        # Проверяем, что все assets материализовались
        assert result.output_for_node("raw_orders") is not None
        assert result.output_for_node("cleaned_orders") is not None
        assert result.output_for_node("revenue_report") is not None
        assert result.output_for_node("top_products") is not None
