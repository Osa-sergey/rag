"""
Тесты для Example 06: Dagster + Temporal Integration.

Демонстрирует:
  - Тестирование mock Temporal client
  - Полный цикл: ETL → submit → (Temporal completes) → sensor → deploy
  - Callback pattern через event bus
  - Sensor evaluation с mock-данными
"""

from dagster import materialize, build_sensor_context

from dagster_examples.ex06_temporal_integration.definitions import (
    # Mock infrastructure
    MockTemporalClient,
    MockEventBus,
    WorkflowStatus,
    temporal_client,
    event_bus,
    # Assets
    training_data,
    normalized_data,
    submit_to_temporal,
    deploy_model,
    # Sensor
    temporal_completion_sensor,
    # Resources
    TemporalResource,
    EventBusResource,
)


class TestMockTemporalClient:
    """Тесты mock Temporal client."""

    def test_start_workflow(self):
        client = MockTemporalClient()
        wf_id = client.start_workflow("TestWorkflow", {"param": 1})
        assert wf_id.startswith("wf-")
        assert client.get_status(wf_id) == WorkflowStatus.PENDING

    def test_complete_workflow(self):
        client = MockTemporalClient()
        wf_id = client.start_workflow("TestWorkflow", {})
        client.complete_workflow(wf_id, {"accuracy": 0.95})
        assert client.get_status(wf_id) == WorkflowStatus.COMPLETED
        assert client.get_result(wf_id) == {"accuracy": 0.95}

    def test_nonexistent_workflow(self):
        client = MockTemporalClient()
        assert client.get_status("nonexistent") == WorkflowStatus.FAILED
        assert client.get_result("nonexistent") is None


class TestMockEventBus:
    """Тесты mock event bus."""

    def test_dagster_to_temporal(self):
        bus = MockEventBus()
        bus.send_to_temporal({"action": "train"})
        msg = bus.receive_temporal_task()
        assert msg == {"action": "train"}

    def test_temporal_to_dagster(self):
        bus = MockEventBus()
        bus.send_to_dagster({"result": "done"})
        msg = bus.receive_dagster_result()
        assert msg == {"result": "done"}

    def test_empty_bus(self):
        bus = MockEventBus()
        assert bus.receive_dagster_result() is None
        assert bus.receive_temporal_task() is None


class TestETLPhase:
    """Тесты Phase 1: ETL Pipeline."""

    def test_training_data(self):
        result = materialize([training_data])
        assert result.success
        data = result.output_for_node("training_data")
        assert len(data) == 4
        assert "feature_1" in data[0]

    def test_normalized_data(self):
        result = materialize([training_data, normalized_data])
        assert result.success
        data = result.output_for_node("normalized_data")
        assert len(data) == 4
        # Все значения должны быть <= 1.0 после нормализации
        for row in data:
            assert row["feature_1"] <= 1.0
            assert row["feature_2"] <= 1.0

    def test_submit_to_temporal(self):
        """ETL + отправка в Temporal."""
        # Очищаем глобальное состояние
        temporal_client._workflows.clear()
        event_bus.dagster_to_temporal.clear()

        result = materialize(
            [training_data, normalized_data, submit_to_temporal],
            resources={
                "temporal": TemporalResource(),
            },
        )
        assert result.success
        output = result.output_for_node("submit_to_temporal")
        assert output["status"] == "submitted"
        assert output["workflow_id"].startswith("wf-")


class TestTemporalCompletionSensor:
    """Тесты sensor'а для результатов Temporal."""

    def setup_method(self):
        event_bus.temporal_to_dagster.clear()

    def test_skip_when_no_results(self):
        """Sensor пропускает, если нет результатов."""
        context = build_sensor_context()
        results = list(temporal_completion_sensor(context))
        assert len(results) == 1
        from dagster import SkipReason
        assert isinstance(results[0], SkipReason)

    def test_run_request_on_completion(self):
        """Sensor создаёт RunRequest при получении результата от Temporal."""
        event_bus.send_to_dagster({
            "workflow_id": "wf-test123",
            "accuracy": 0.92,
            "model_path": "/models/rf_v1.pkl",
        })

        context = build_sensor_context()
        results = list(temporal_completion_sensor(context))

        assert len(results) == 1
        from dagster import RunRequest
        assert isinstance(results[0], RunRequest)
        assert results[0].run_key == "deploy-wf-test123"


class TestFullIntegrationFlow:
    """
    Полный интеграционный тест:
    ETL (Dagster) → Submit (Temporal) → Callback → Deploy (Dagster)
    """

    def setup_method(self):
        temporal_client._workflows.clear()
        event_bus.dagster_to_temporal.clear()
        event_bus.temporal_to_dagster.clear()

    def test_end_to_end(self):
        """
        Сценарий:
        1. Dagster выполняет ETL и отправляет в Temporal
        2. Temporal завершает обучение (mock)
        3. Результат публикуется в event_bus
        4. Sensor забирает → RunRequest для deploy
        """
        # Phase 1: ETL + submit
        result = materialize(
            [training_data, normalized_data, submit_to_temporal],
            resources={"temporal": TemporalResource()},
        )
        assert result.success
        submit_output = result.output_for_node("submit_to_temporal")
        wf_id = submit_output["workflow_id"]

        # Phase 2: Temporal завершает обучение (имитация)
        temporal_client.complete_workflow(wf_id, {
            "accuracy": 0.95,
            "model_path": f"/models/{wf_id}.pkl",
        })

        # Phase 3: Публикация результата в шину (имитация Temporal worker)
        training_result = temporal_client.get_result(wf_id)
        event_bus.send_to_dagster({
            "workflow_id": wf_id,
            "accuracy": training_result["accuracy"],
            "model_path": training_result["model_path"],
        })

        # Phase 4: Sensor обнаруживает результат
        context = build_sensor_context()
        sensor_results = list(temporal_completion_sensor(context))
        assert len(sensor_results) == 1
        from dagster import RunRequest
        assert isinstance(sensor_results[0], RunRequest)
        assert sensor_results[0].run_key == f"deploy-{wf_id}"

        # Проверяем, что run_config содержит правильные данные
        run_config = sensor_results[0].run_config
        deploy_config = run_config["ops"]["deploy_model"]["config"]
        assert deploy_config["workflow_id"] == wf_id
        assert deploy_config["model_accuracy"] == 0.95
