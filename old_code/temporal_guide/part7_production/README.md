# Часть VII. Production

> Observability, производительность, интеграция с FastAPI/Kafka/k8s, production checklist.

**Содержание**
13. [Observability](#13-observability)
14. [Производительность и масштабирование](#14-производительность-и-масштабирование)
15. [Интеграция и деплой (FastAPI, Kafka, Kubernetes)](#15-интеграция-и-деплой)
- [Production checklist](#production-checklist)

**Дополнительные примеры в этой папке**
- [examples/fastapi_integration.py](examples/fastapi_integration.py) — типовой паттерн FastAPI + Temporal: POST стартует workflow, GET читает status через query.
- [examples/prometheus_runtime.py](examples/prometheus_runtime.py) — настройка `Runtime` с Prometheus и список ключевых метрик.
- [examples/kafka_to_temporal.py](examples/kafka_to_temporal.py) — скелет «Kafka consumer → signal_with_start» с idempotency через `workflow_id = event.key`.

---

## 13. Observability

### 13.1 Web UI

Темпоральный UI (по умолчанию `http://localhost:8233` для dev-server и `http://localhost:8080` для docker-compose):

- **Workflows** — список запусков, фильтры по типу, статусу, времени.
- **Workflow → History** — пошаговая лента событий: `WORKFLOW_TASK_STARTED`, `ACTIVITY_TASK_SCHEDULED` и т.д.
- **Pending Activities** — что зависло, сколько attempts, последний error.
- **Stack Traces** — снимок async-стека через query (`__stack_trace`).

### 13.2 Метрики Prometheus

```python
from temporalio.runtime import Runtime, TelemetryConfig, PrometheusConfig

runtime = Runtime(telemetry=TelemetryConfig(
    metrics=PrometheusConfig(bind_address="0.0.0.0:9000"),
))
client = await Client.connect("localhost:7233", runtime=runtime)
```

Ключевые метрики:
- `temporal_request_latency` — латентность gRPC к серверу.
- `temporal_long_request_latency` — long-poll'ы.
- `temporal_workflow_task_execution_failed` — провалы workflow task (часто = non-determinism).
- `temporal_activity_execution_failed` — провалы activity.
- `temporal_workflow_task_schedule_to_start_latency` — насколько worker'ы загружены.

→ Готовый snippet: [examples/prometheus_runtime.py](examples/prometheus_runtime.py).

### 13.3 Логирование

В activity — обычный логгер; в workflow — `workflow.logger`:

```python
@workflow.run
async def run(self, ...) -> ...:
    workflow.logger.info("starting", extra={"order_id": order.id})
```

Логгер автоматически добавляет `WorkflowID`, `RunID`, `WorkflowType`. На replay-фрагменты лог не дублируется.

### 13.4 Tracing (OpenTelemetry)

```python
from temporalio.contrib.opentelemetry import TracingInterceptor

client = await Client.connect(
    "localhost:7233",
    interceptors=[TracingInterceptor()],
)
```

Trace связывает: «HTTP-запрос в FastAPI → start_workflow → workflow tasks → activity → внешний HTTP».

---

## 14. Производительность и масштабирование

### 14.1 Throughput одного worker

Реалистичный потолок:
- ~1000 workflow tasks/сек на CPU-bound коде.
- ~5000+ activity-executions/сек для лёгкого I/O.

Цифры приблизительные и сильно зависят от размера history и workflow complexity. Реальные числа надо мерить.

### 14.2 Масштабирование

- **Скейл worker'ов**: запустить N процессов с одним и тем же task queue.
- **Sticky workflow cache**: workflow остаётся «прилипшим» к worker'у, чтобы не делать replay каждый раз. Управляется флагами `max_cached_workflows`.
- **Sharding по task queue**: см. bulkhead в [Части IV](../part4_reliability_patterns/README.md#84-bulkhead).
- **Скейл server'а**: Cassandra/PG-кластер; Frontend/History/Matching как отдельные deployment в k8s.

### 14.3 Anti-patterns по производительности

- **Большие inputs/outputs activity**: payload пишется в history, размер ограничен (по умолчанию 2MB на event). Лучше — id + читать из object storage в activity.
- **Часовые workflow с тысячами шагов**: history вырастет, replay станет медленным. Делите на child workflows + continue-as-new.
- **Одна task queue на всё**: расфасовывайте.
- **Слишком короткие activity**: для микро-операций накладные расходы Temporal съедят всё. Группируйте.

---

## 15. Интеграция и деплой

### 15.1 FastAPI + Temporal

Типовой паттерн: FastAPI принимает запрос, стартует workflow и возвращает 202 со ссылкой:

```python
@app.post("/orders", status_code=202)
async def create_order(req: OrderRequest) -> dict:
    handle = await client.start_workflow(
        OrderWorkflow.run, req,
        id=f"order-{req.id}",
        task_queue="orders",
        execution_timeout=timedelta(hours=1),
    )
    return {"workflow_id": handle.id, "run_id": handle.result_run_id}

@app.get("/orders/{order_id}")
async def get_order(order_id: str) -> dict:
    handle = client.get_workflow_handle(f"order-{order_id}")
    desc = await handle.describe()
    status = await handle.query(OrderWorkflow.get_status)
    return {"workflow_status": desc.status.name, "business_status": status}
```

Worker — отдельный deployment, не привязан к FastAPI. Так его можно скейлить независимо.

→ Полный рабочий пример: [examples/fastapi_integration.py](examples/fastapi_integration.py).

### 15.2 Kafka + Temporal

Два паттерна:
- **Kafka → Temporal**: consumer читает событие, делает `signal_with_start_workflow`. Idempotency через `workflow_id = event.key`.
- **Temporal → Kafka**: activity публикует в Kafka. Идемпотентный продюсер + `transactional.id` обеспечивают exactly-once.

Не пытайтесь заменить Kafka на Temporal или наоборот: Kafka — pub/sub backbone (миллионы событий/сек), Temporal — orchestrator stateful-процессов (тысячи параллельных, каждый на дни).

→ Скелет: [examples/kafka_to_temporal.py](examples/kafka_to_temporal.py).

### 15.3 CI/CD

Минимально:
- В CI прогоняйте unit-тесты с `WorkflowEnvironment.start_local()`.
- Используйте **Replayer** для проверки совместимости новой версии workflow с историей старых (см. [Часть VI](../part6_advanced/README.md#114-replayer-в-ci)).
- Для миграций — feature flag через signal, чтобы можно было перевести трафик постепенно.

### 15.4 Kubernetes

```
+----------------------+       +-------------------+
| temporal (helm chart)| ◄──── | worker Deployment |
|  - frontend          |       |  replicas: 5      |
|  - history           |       |  resources:       |
|  - matching          |       |    cpu: 1, mem 1G |
|  - postgres          |       +-------------------+
+----------------------+
        ▲
        │
+----------------------+
| API gateway / FastAPI|
+----------------------+
```

Рекомендации:
- Используйте официальный Helm chart [temporalio/helm-charts](https://github.com/temporalio/helm-charts).
- Worker deployment с `terminationGracePeriodSeconds` >= max activity duration (для graceful drain).
- HPA по метрике `schedule_to_start_latency` или CPU.
- Retention policy на namespace: history хранится по дефолту 7-30 дней.
- Резервные копии БД — обязательны: история = ваш source of truth.

---

## Production checklist

- [ ] Все activity идемпотентны или используют идемпотентные ключи.
- [ ] У каждой activity явный `start_to_close_timeout`.
- [ ] У каждой activity явная `RetryPolicy` с `maximum_attempts` и `non_retryable_error_types`.
- [ ] У workflow есть `execution_timeout`.
- [ ] Long-running activity шлют `heartbeat`.
- [ ] Долгие циклы используют `continue_as_new`.
- [ ] Изменения логики защищены `workflow.patched()`.
- [ ] Bulkhead: task queue разделены по бизнес-доменам.
- [ ] Прометей метрики собираются, alert'ы на `task_schedule_to_start_latency` настроены.
- [ ] Replayer прогоняется в CI на сэмпле production-историй.
- [ ] Backup database настроен и проверен на restore.

---

**← Назад:** [Часть VI — Продвинутые темы](../part6_advanced/README.md) | **↑ К содержанию курса:** [temporal_tutorial.md](../temporal_tutorial.md)
