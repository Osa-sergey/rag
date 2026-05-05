"""
Example 02 — Resources & IO Managers: разделение ввода-вывода и вычислений.

Демонстрирует ключевые концепции:
  - ConfigurableResource — подменяемые внешние зависимости
  - IOManager — управление сериализацией/десериализацией данных
  - Режимы test/prod через подмену ресурсов
  - Чистые функции compute без привязки к инфраструктуре

В Airflow операторы (SparkSubmitOperator, PostgresOperator) жёстко привязаны
к инфраструктуре — без полного deploy невозможно тестировать.
Dagster разделяет бизнес-логику и IO: одна и та же логика работает
с файловой системой (test) и S3 (prod).

Источник: https://habr.com/ru/articles/867132/
"""

from __future__ import annotations

import json
from typing import Any

from dagster import (
    asset,
    Definitions,
    ConfigurableResource,
    ConfigurableIOManager,
    InputContext,
    OutputContext,
    define_asset_job,
    AssetSelection,
)


# ---------------------------------------------------------------------------
# Resources: внешние зависимости, подменяемые между средами
# ---------------------------------------------------------------------------

class ExternalAPIClient(ConfigurableResource):
    """
    Ресурс-клиент для внешнего API.
    В test — возвращает фиктивные данные.
    В prod — ходил бы по HTTP.
    """
    base_url: str = "https://api.example.com"
    api_key: str = "test-key"

    def fetch_users(self) -> list[dict]:
        """Mock: возвращает тестовых пользователей."""
        return [
            {"id": 1, "name": "Alice", "email": "alice@example.com", "active": True},
            {"id": 2, "name": "Bob",   "email": "bob@example.com",   "active": False},
            {"id": 3, "name": "Carol", "email": "carol@example.com", "active": True},
        ]


class NotificationService(ConfigurableResource):
    """
    Ресурс для отправки уведомлений.
    В test — просто логирует. В prod — отправлял бы email/Slack.
    """
    channel: str = "test-log"
    _sent: list[str] = []

    def send(self, message: str) -> None:
        self._sent.append(f"[{self.channel}] {message}")

    def get_sent(self) -> list[str]:
        return list(self._sent)


# ---------------------------------------------------------------------------
# IO Manager: управление хранением данных между шагами
# ---------------------------------------------------------------------------

class InMemoryIOManager(ConfigurableIOManager):
    """
    IO Manager для тестов: хранит данные в памяти (dict).
    В prod можно подменить на S3IOManager, GCSIOManager и т.д.

    Это ключевое преимущество Dagster: бизнес-логика asset'ов
    не зависит от способа хранения данных.
    """

    def __init__(self, **kwargs: Any):
        super().__init__(**kwargs)
        self._storage: dict[str, Any] = {}

    def handle_output(self, context: OutputContext, obj: Any) -> None:
        key = self._get_key(context)
        self._storage[key] = obj
        context.log.info(f"InMemoryIOManager: сохранён ключ '{key}'")

    def load_input(self, context: InputContext) -> Any:
        key = self._get_key(context)
        context.log.info(f"InMemoryIOManager: загружен ключ '{key}'")
        return self._storage[key]

    @staticmethod
    def _get_key(context: OutputContext | InputContext) -> str:
        return "/".join(context.asset_key.path)


class JsonFileIOManager(ConfigurableIOManager):
    """
    IO Manager для «prod»: сериализует в JSON-файлы.
    Демонстрирует подменяемость — та же бизнес-логика,
    другой способ хранения.
    """
    output_dir: str = "/tmp/dagster_outputs"

    def handle_output(self, context: OutputContext, obj: Any) -> None:
        import os
        os.makedirs(self.output_dir, exist_ok=True)
        key = "_".join(context.asset_key.path)
        path = os.path.join(self.output_dir, f"{key}.json")
        with open(path, "w") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        context.log.info(f"JsonFileIOManager: записано в {path}")

    def load_input(self, context: InputContext) -> Any:
        import os
        key = "_".join(context.asset_key.path)
        path = os.path.join(self.output_dir, f"{key}.json")
        with open(path) as f:
            return json.load(f)


# ---------------------------------------------------------------------------
# Assets: чистые функции, не зависящие от IO
# ---------------------------------------------------------------------------

@asset(group_name="user_pipeline")
def users(api_client: ExternalAPIClient) -> list[dict]:
    """Загружает пользователей из внешнего API."""
    return api_client.fetch_users()


@asset(group_name="user_pipeline")
def active_users(users: list[dict]) -> list[dict]:
    """Фильтрует только активных пользователей. Чистая функция."""
    return [u for u in users if u.get("active")]


@asset(group_name="user_pipeline")
def user_summary(
    active_users: list[dict],
    notifier: NotificationService,
) -> dict:
    """
    Формирует сводку и отправляет уведомление.
    Notifier — ресурс, подменяемый между средами.
    """
    summary = {
        "total_active": len(active_users),
        "emails": [u["email"] for u in active_users],
    }
    notifier.send(f"Обработано {summary['total_active']} активных пользователей")
    return summary


# ---------------------------------------------------------------------------
# Job
# ---------------------------------------------------------------------------

user_pipeline_job = define_asset_job(
    name="user_pipeline_job",
    selection=AssetSelection.groups("user_pipeline"),
)


# ---------------------------------------------------------------------------
# Definitions: test environment (in-memory IO, mock API)
# ---------------------------------------------------------------------------

test_defs = Definitions(
    assets=[users, active_users, user_summary],
    jobs=[user_pipeline_job],
    resources={
        "io_manager": InMemoryIOManager(),
        "api_client": ExternalAPIClient(base_url="http://localhost", api_key="test"),
        "notifier": NotificationService(channel="test"),
    },
)

# Для prod можно было бы сделать:
# prod_defs = Definitions(
#     assets=[users, active_users, user_summary],
#     resources={
#         "io_manager": JsonFileIOManager(output_dir="/data/prod"),
#         "api_client": ExternalAPIClient(base_url="https://real-api.com", api_key="REAL_KEY"),
#         "notifier": NotificationService(channel="slack"),
#     },
# )
