"""
Example 06 — Dagster + Temporal: интеграция двух оркестраторов через очередь.

Сценарий:
  1. Dagster запускает ETL-пайплайн (extract → transform)
  2. После transform Dagster отправляет задачу в Temporal (через mock-очередь)
  3. Temporal выполняет long-running workflow (ML training) — имитация mock'ом
  4. Dagster sensor опрашивает очередь результатов Temporal
  5. При получении результата Dagster запускает post-processing (deploy model)

Зачем совмещать:
  - Dagster: data-aware orchestration, asset catalog, metadata, lineage
  - Temporal: durable execution, long-running workflows, retry/compensation
  - Вместе: ETL (Dagster) → ML (Temporal) → Deploy (Dagster)

Связка через очередь сообщений — стандартный паттерн интеграции.
"""

from __future__ import annotations

import uuid
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from dagster import (
    asset,
    sensor,
    define_asset_job,
    Definitions,
    RunRequest,
    SensorEvaluationContext,
    AssetSelection,
    SkipReason,
    ConfigurableResource,
    Output,
    MetadataValue,
)


# =========================================================================
# Mock Infrastructure
# =========================================================================

class WorkflowStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class TemporalWorkflowResult:
    """Результат выполнения Temporal workflow."""
    workflow_id: str
    status: WorkflowStatus
    result: dict | None = None
    error: str | None = None


@dataclass
class MockTemporalClient:
    """
    Mock Temporal Client.
    В реальности — temporalio.client.Client.

    Имитирует:
      - start_workflow() — запуск workflow
      - get_result() — получение результата
    """
    _workflows: dict[str, TemporalWorkflowResult] = field(default_factory=dict)

    def start_workflow(
        self,
        workflow_name: str,
        args: dict,
        task_queue: str = "ml-training",
    ) -> str:
        """Запускает workflow (mock). Возвращает workflow_id."""
        wf_id = f"wf-{uuid.uuid4().hex[:8]}"
        self._workflows[wf_id] = TemporalWorkflowResult(
            workflow_id=wf_id,
            status=WorkflowStatus.PENDING,
        )
        return wf_id

    def complete_workflow(self, workflow_id: str, result: dict) -> None:
        """Помощник для тестов: завершает workflow с результатом."""
        if workflow_id in self._workflows:
            self._workflows[workflow_id].status = WorkflowStatus.COMPLETED
            self._workflows[workflow_id].result = result

    def get_status(self, workflow_id: str) -> WorkflowStatus:
        wf = self._workflows.get(workflow_id)
        return wf.status if wf else WorkflowStatus.FAILED

    def get_result(self, workflow_id: str) -> dict | None:
        wf = self._workflows.get(workflow_id)
        return wf.result if wf else None


@dataclass
class MockEventBus:
    """
    Mock шина событий между Dagster и Temporal.
    Два канала:
      - dagster_to_temporal: задачи для Temporal
      - temporal_to_dagster: результаты от Temporal
    """
    dagster_to_temporal: deque = field(default_factory=deque)
    temporal_to_dagster: deque = field(default_factory=deque)

    def send_to_temporal(self, message: dict) -> None:
        self.dagster_to_temporal.append(message)

    def send_to_dagster(self, message: dict) -> None:
        self.temporal_to_dagster.append(message)

    def receive_dagster_result(self) -> dict | None:
        return self.temporal_to_dagster.popleft() if self.temporal_to_dagster else None

    def receive_temporal_task(self) -> dict | None:
        return self.dagster_to_temporal.popleft() if self.dagster_to_temporal else None


# Глобальные mock-экземпляры
temporal_client = MockTemporalClient()
event_bus = MockEventBus()


# =========================================================================
# Dagster Resources
# =========================================================================

class TemporalResource(ConfigurableResource):
    """
    Dagster ресурс — обёртка над Temporal Client.
    В реальной интеграции: подключение к Temporal через gRPC.
    """
    temporal_address: str = "localhost:7233"
    namespace: str = "default"

    def start_ml_training(self, training_params: dict) -> str:
        """Запускает ML training workflow в Temporal."""
        wf_id = temporal_client.start_workflow(
            workflow_name="MLTrainingWorkflow",
            args=training_params,
            task_queue="ml-training",
        )
        # Публикуем в шину для прозрачности
        event_bus.send_to_temporal({
            "workflow_id": wf_id,
            "action": "start_training",
            "params": training_params,
        })
        return wf_id

    def get_training_status(self, workflow_id: str) -> str:
        return temporal_client.get_status(workflow_id).value

    def get_training_result(self, workflow_id: str) -> dict | None:
        return temporal_client.get_result(workflow_id)


class EventBusResource(ConfigurableResource):
    """Ресурс для доступа к шине событий."""

    def consume_result(self) -> dict | None:
        return event_bus.receive_dagster_result()

    def publish_completion(self, data: dict) -> None:
        event_bus.send_to_dagster(data)


# =========================================================================
# Phase 1: ETL Pipeline (Dagster)
# =========================================================================

@asset(
    group_name="etl_phase",
    description="Извлекает обучающие данные (ETL extract).",
)
def training_data() -> Output[list[dict]]:
    """Шаг 1: извлечение данных для ML."""
    data = [
        {"feature_1": 1.2, "feature_2": 3.4, "label": 0},
        {"feature_1": 5.6, "feature_2": 7.8, "label": 1},
        {"feature_1": 9.0, "feature_2": 1.1, "label": 0},
        {"feature_1": 2.3, "feature_2": 4.5, "label": 1},
    ]
    return Output(
        value=data,
        metadata={
            "row_count": MetadataValue.int(len(data)),
            "features": MetadataValue.json(["feature_1", "feature_2"]),
        },
    )


@asset(
    group_name="etl_phase",
    description="Нормализует данные (ETL transform).",
)
def normalized_data(
    training_data: list[dict],
) -> Output[list[dict]]:
    """Шаг 2: нормализация/подготовка данных."""
    # Простая нормализация (mock)
    all_f1 = [d["feature_1"] for d in training_data]
    all_f2 = [d["feature_2"] for d in training_data]
    max_f1, max_f2 = max(all_f1), max(all_f2)

    normalized = [
        {
            "feature_1": round(d["feature_1"] / max_f1, 4),
            "feature_2": round(d["feature_2"] / max_f2, 4),
            "label": d["label"],
        }
        for d in training_data
    ]
    return Output(
        value=normalized,
        metadata={
            "row_count": MetadataValue.int(len(normalized)),
            "normalization": MetadataValue.text("min-max scaling"),
        },
    )


@asset(
    group_name="etl_phase",
    description="Отправляет задачу на обучение в Temporal.",
)
def submit_to_temporal(
    context,
    normalized_data: list[dict],
    temporal: TemporalResource,
) -> Output[dict]:
    """
    Шаг 3: fire & forget — Dagster отправляет данные в Temporal.
    Дальнейшее обучение — ответственность Temporal (durable execution).
    """
    wf_id = temporal.start_ml_training({
        "data_size": len(normalized_data),
        "model_type": "random_forest",
        "hyperparams": {"n_estimators": 100, "max_depth": 10},
    })

    context.log.info(f"Temporal workflow запущен: {wf_id}")

    return Output(
        value={"workflow_id": wf_id, "status": "submitted"},
        metadata={
            "temporal_workflow_id": MetadataValue.text(wf_id),
            "model_type": MetadataValue.text("random_forest"),
        },
    )


# =========================================================================
# Phase 2: Post-processing (запускается sensor'ом после Temporal)
# =========================================================================

@asset(
    group_name="deploy_phase",
    description="Деплоит модель после обучения в Temporal.",
)
def deploy_model(context) -> Output[dict]:
    """
    Запускается ПОСЛЕ того, как Temporal завершил обучение.
    Sensor кладёт данные workflow в run_config.
    """
    # Получаем данные от sensor через run_config
    deploy_config = context.run.run_config.get("ops", {}).get(
        "deploy_model", {}
    ).get("config", {})

    workflow_id = deploy_config.get("workflow_id", "unknown")
    model_accuracy = deploy_config.get("model_accuracy", 0.0)
    model_path = deploy_config.get("model_path", "")

    context.log.info(
        f"Деплой модели: workflow={workflow_id}, accuracy={model_accuracy}"
    )

    deployment = {
        "workflow_id": workflow_id,
        "model_accuracy": model_accuracy,
        "model_path": model_path,
        "deployed": True,
        "endpoint": f"/api/v1/predict/{workflow_id}",
    }

    return Output(
        value=deployment,
        metadata={
            "workflow_id": MetadataValue.text(workflow_id),
            "accuracy": MetadataValue.float(model_accuracy),
            "endpoint": MetadataValue.url(f"http://ml-service{deployment['endpoint']}"),
        },
    )


# =========================================================================
# Jobs
# =========================================================================

etl_job = define_asset_job(
    name="etl_and_submit_job",
    selection=AssetSelection.groups("etl_phase"),
    description="ETL + отправка в Temporal",
)

deploy_job = define_asset_job(
    name="deploy_model_job",
    selection=AssetSelection.groups("deploy_phase"),
    description="Деплой модели после обучения в Temporal",
)


# =========================================================================
# Sensor: слушает результат Temporal
# =========================================================================

@sensor(
    job=deploy_job,
    minimum_interval_seconds=15,
    description="Опрашивает шину событий для результатов Temporal workflow.",
)
def temporal_completion_sensor(context: SensorEvaluationContext):
    """
    Паттерн callback через очередь:
      1. Temporal завершает workflow
      2. Результат публикуется в шину (temporal_to_dagster)
      3. Sensor забирает результат и создаёт RunRequest
      4. Dagster запускает deploy_model job

    Это позволяет интегрировать два оркестратора без прямой связи.
    """
    result = event_bus.receive_dagster_result()

    if result is None:
        yield SkipReason("Нет завершённых Temporal workflow'ов")
        return

    workflow_id = result.get("workflow_id", "unknown")
    context.log.info(f"Получен результат от Temporal: {workflow_id}")

    yield RunRequest(
        run_key=f"deploy-{workflow_id}",
        run_config={
            "ops": {
                "deploy_model": {
                    "config": {
                        "workflow_id": workflow_id,
                        "model_accuracy": result.get("accuracy", 0.0),
                        "model_path": result.get("model_path", ""),
                    }
                }
            }
        },
    )


# =========================================================================
# Definitions
# =========================================================================

defs = Definitions(
    assets=[training_data, normalized_data, submit_to_temporal, deploy_model],
    jobs=[etl_job, deploy_job],
    sensors=[temporal_completion_sensor],
    resources={
        "temporal": TemporalResource(),
        "event_bus": EventBusResource(),
    },
)
