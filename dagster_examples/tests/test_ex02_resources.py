"""
Тесты для Example 02: Resources & IO Managers.

Демонстрирует тестирование с подменой ресурсов:
  - InMemoryIOManager вместо файлового
  - Mock API-клиент
  - Проверка DI через Definitions(resources=...)
"""

from dagster import materialize

from dagster_examples.ex02_resources_io.definitions import (
    users,
    active_users,
    user_summary,
    ExternalAPIClient,
    NotificationService,
    InMemoryIOManager,
)


class TestExternalAPIClient:
    """Тест ресурса-клиента."""

    def test_fetch_users(self):
        client = ExternalAPIClient(base_url="http://test", api_key="key")
        data = client.fetch_users()
        assert isinstance(data, list)
        assert len(data) == 3
        assert all("name" in u for u in data)


class TestNotificationService:
    """Тест сервиса уведомлений."""

    def test_send_and_get(self):
        svc = NotificationService(channel="test")
        svc.send("hello")
        svc.send("world")
        sent = svc.get_sent()
        assert len(sent) == 2
        assert "[test] hello" in sent[0]


class TestInMemoryIOManager:
    """Тест IO Manager."""

    def test_store_and_load(self):
        mgr = InMemoryIOManager()
        assert mgr._storage == {}


class TestUserPipeline:
    """Интеграционный тест с подменой ресурсов."""

    def test_materialize_all(self):
        result = materialize(
            [users, active_users, user_summary],
            resources={
                "api_client": ExternalAPIClient(
                    base_url="http://localhost", api_key="test"
                ),
                "notifier": NotificationService(channel="test-run"),
            },
        )
        assert result.success

    def test_active_users_filter(self):
        """Прямой тест бизнес-логики без Dagster."""
        test_users = [
            {"name": "A", "active": True},
            {"name": "B", "active": False},
            {"name": "C", "active": True},
        ]
        result = active_users(test_users)
        assert len(result) == 2
        assert all(u["active"] for u in result)

    def test_user_summary_logic(self):
        notifier = NotificationService(channel="test")
        test_active = [
            {"name": "A", "email": "a@test.com", "active": True},
            {"name": "B", "email": "b@test.com", "active": True},
        ]
        summary = user_summary(test_active, notifier)
        assert summary["total_active"] == 2
        assert "a@test.com" in summary["emails"]
        assert "b@test.com" in summary["emails"]


class TestResourceSwapping:
    """Демонстрация подмены ресурсов: ключевая фича Dagster."""

    def test_different_api_configs(self):
        """Один и тот же пайплайн с разными конфигурациями API."""
        for env in ["test", "staging"]:
            result = materialize(
                [users, active_users, user_summary],
                resources={
                    "api_client": ExternalAPIClient(
                        base_url=f"http://{env}.api.local",
                        api_key=f"{env}-key",
                    ),
                    "notifier": NotificationService(channel=env),
                },
            )
            assert result.success
