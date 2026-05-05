# Dagster Examples — обзор возможностей + интеграция с Temporal

> Набор примеров по ключевым возможностям [Dagster](https://dagster.io/) — оркестратора данных следующего поколения.
> На основе статьи: [Отход от Airflow: почему Dagster — это оркестратор данных следующего поколения](https://habr.com/ru/articles/867132/)

## Содержание

| Пример | Тема | Концепции Dagster |
|--------|------|-------------------|
| [ex01](#example-01--assets--jobs) | Assets & Jobs | `@asset`, типизированные зависимости, `define_asset_job`, `materialize()` |
| [ex02](#example-02--resources--io-managers) | Resources & IO | `ConfigurableResource`, `IOManager`, DI, test/prod среды |
| [ex03](#example-03--sensors--queues) | Sensors & Queues | `@sensor`, `RunRequest`, mock-очередь, callback pattern |
| [ex04](#example-04--schedules--partitions) | Schedules & Partitions | `@schedule`, `DailyPartitionsDefinition`, `StaticPartitionsDefinition` |
| [ex05](#example-05--metadata--asset-catalog) | Metadata & Catalog | `MetadataValue`, `AssetCheck`, structured event log |
| [ex06](#example-06--dagster--temporal) | Dagster + Temporal | Интеграция через event bus, sensor callback, durable execution |

## Быстрый старт

```bash
# Установка зависимостей (dagster уже в pyproject.toml)
cd d:\repo\airflow\habr
pip install -e .

# Запуск всех тестов модуля
python -m pytest dagster_examples/tests/ -v

# Запуск конкретного примера
python -m pytest dagster_examples/tests/test_ex01_assets.py -v

# Запуск Dagit UI для интерактивного изучения (опционально)
dagster dev -m dagster_examples.ex01_assets_and_jobs.definitions
```

> **Все тесты работают без внешних сервисов** — ни Dagster daemon, ни RabbitMQ, ни Temporal не нужны.

---

## Example 01 — Assets & Jobs

**Файл:** `ex01_assets_and_jobs/definitions.py`

### Концепция (из статьи)

В Airflow DAG — просто набор задач с зависимостями **выполнения**. Dagster моделирует зависимости **данных**: каждый asset явно объявляет входы/выходы → ошибки обнаруживаются раньше, графы самоописательны.

### Что демонстрирует

```
raw_orders ──→ cleaned_orders ──→ revenue_report
                        │
                        └──────→ top_products
```

- `@asset` с типизированными зависимостями (`list[dict]`, `dict`)
- Автоматическое построение графа по аргументам функций
- `AssetSelection.groups()` — группировка assets
- `materialize()` — выполнение in-memory без инфраструктуры

### Ключевой код

```python
from dagster import asset

@asset
def raw_orders() -> list[dict]:
    return [{"id": 1, "product": "Laptop", "amount": 1200, "status": "completed"}, ...]

@asset
def cleaned_orders(raw_orders: list[dict]) -> list[dict]:
    # Dagster автоматически понимает зависимость по имени параметра
    return [o for o in raw_orders if o["status"] == "completed"]

@asset
def revenue_report(cleaned_orders: list[dict]) -> dict:
    total = sum(o["amount"] for o in cleaned_orders)
    return {"total_revenue": total, "order_count": len(cleaned_orders)}
```

### Тестирование

```python
from dagster import materialize

def test_full_pipeline():
    result = materialize([raw_orders, cleaned_orders, revenue_report])
    assert result.success
    assert result.output_for_node("revenue_report")["total_revenue"] > 0

# Или прямой вызов как обычной функции:
def test_logic():
    data = [{"amount": 100, "status": "completed"}]
    report = revenue_report(data)
    assert report["total_revenue"] == 100
```

---

## Example 02 — Resources & IO Managers

**Файл:** `ex02_resources_io/definitions.py`

### Концепция (из статьи)

В Airflow операторы (`SparkSubmitOperator`, `PostgresOperator`) жёстко привязаны к инфраструктуре — без полного деплоя тестирование невозможно. Dagster разделяет бизнес-логику и IO через подменяемые ресурсы.

### Что демонстрирует

- `ConfigurableResource` — внешние API как подменяемые зависимости
- `ConfigurableIOManager` — in-memory (test) vs JSON (prod)
- Dependency Injection через `Definitions(resources={...})`
- Один и тот же pipeline с разными конфигурациями

### Ключевой код

```python
from dagster import ConfigurableResource, ConfigurableIOManager

class ExternalAPIClient(ConfigurableResource):
    base_url: str = "https://api.example.com"
    def fetch_users(self) -> list[dict]: ...

class InMemoryIOManager(ConfigurableIOManager):
    """Для тестов — всё в памяти."""
    def handle_output(self, context, obj): ...
    def load_input(self, context): ...

# Test environment
test_defs = Definitions(
    assets=[users, active_users, user_summary],
    resources={
        "io_manager": InMemoryIOManager(),
        "api_client": ExternalAPIClient(base_url="http://localhost"),
    },
)
```

---

## Example 03 — Sensors & Queues

**Файл:** `ex03_sensors_queues/definitions.py`

### Концепция (из статьи)

В Airflow sensor — задача, которая занимает рабочий слот и может работать бесконечно. В Dagster sensor — лёгкая функция, вызываемая демоном периодически. Sensors и schedules — равноправные участники.

### Что демонстрирует

```
[RabbitMQ/Redis] ──→ queue_sensor ──→ RunRequest ──→ process_task ──→ publish_callback ──→ [Result Queue]
```

- `MockMessageQueue` — имитация RabbitMQ (publish/consume/peek)
- `@sensor` — опрос очереди, генерация `RunRequest` с конфигурацией
- **Callback pattern**: результат обработки публикуется обратно в очередь
- `SkipReason` — пропуск при пустой очереди

### Ключевой код

```python
@sensor(job=queue_processing_job, minimum_interval_seconds=10)
def queue_sensor(context):
    msg = message_queue.consume("incoming_tasks")
    if msg is None:
        yield SkipReason("Очередь пуста")
        return
    yield RunRequest(
        run_key=f"task-{msg['task_id']}",
        run_config={"ops": {"process_task": {"config": msg}}},
    )
```

### Тестирование sensor'а

```python
from dagster import build_sensor_context

def test_sensor_on_message():
    message_queue.publish("incoming_tasks", {"task_id": "42", "payload": "data"})
    context = build_sensor_context()
    results = list(queue_sensor(context))
    assert isinstance(results[0], RunRequest)
```

---

## Example 04 — Schedules & Partitions

**Файл:** `ex04_schedules_partitions/definitions.py`

### Концепция (из статьи)

В Airflow расписание жёстко привязано к DAG. В Dagster структура графа и расписания — независимые концепции. Один job может иметь несколько расписаний. Partitions упрощают batch-processing.

### Что демонстрирует

- `DailyPartitionsDefinition` — партиции по дням (2024-01-01 → 2024-12-31)
- `StaticPartitionsDefinition` — по регионам (europe, asia, americas, africa)
- `ScheduleDefinition` — cron-расписание
- `@schedule` — программное расписание с несколькими `RunRequest`
- Переигрывание конкретной партиции

### Ключевой код

```python
daily_partitions = DailyPartitionsDefinition(start_date="2024-01-01")
region_partitions = StaticPartitionsDefinition(["europe", "asia", "americas", "africa"])

@asset(partitions_def=daily_partitions)
def daily_sales(context) -> dict:
    date = context.partition_key  # "2024-03-15"
    return {"date": date, "revenue": 15000}

@schedule(job=regional_data_job, cron_schedule="0 6 * * 1")
def weekly_regional_schedule(context):
    for region in ["europe", "asia", "americas", "africa"]:
        yield RunRequest(partition_key=region)
```

---

## Example 05 — Metadata & Asset Catalog

**Файл:** `ex05_metadata_catalog/definitions.py`

### Концепция (из статьи)

В Airflow — только raw-логи. В Dagster — структурированный журнал событий: каждый asset публикует метаданные (row_count, schema, preview), которые отображаются в Dagit и сохраняются в истории. Asset Catalog связывает активы с вычислениями.

### Что демонстрирует

- `MetadataValue.int()`, `.float()`, `.md()`, `.json()`, `.url()`, `.text()`
- `Output(metadata={...})` — метаданные в графе
- `@asset_check` — проверки качества данных (уникальность SKU, положительные цены)
- `AssetCheckSeverity.ERROR` / `.WARN`

### Ключевой код

```python
@asset
def products_table(context) -> Output[list[dict]]:
    data = [{"sku": "SKU001", "name": "Ноутбук", "price": 75000}, ...]
    return Output(
        value=data,
        metadata={
            "row_count": MetadataValue.int(len(data)),
            "schema": MetadataValue.json({"sku": "string", "price": "integer"}),
            "preview": MetadataValue.md("| SKU | Name | Price |\n|..."),
        },
    )

@asset_check(asset=products_table)
def unique_skus_check(products_table):
    skus = [p["sku"] for p in products_table]
    return AssetCheckResult(passed=len(set(skus)) == len(skus))
```

---

## Example 06 — Dagster + Temporal

**Файл:** `ex06_temporal_integration/definitions.py`

### Зачем совмещать?

| Dagster | Temporal |
|---------|----------|
| Data-aware orchestration | Durable execution |
| Asset catalog, lineage | Long-running workflows |
| Schedules, sensors | Retry, compensation, saga |
| ETL/batch processing | ML training, API calls |

### Архитектура интеграции

```
Phase 1 (Dagster ETL):
  training_data → normalized_data → submit_to_temporal
                                          │
                                          ▼
                               ┌────────────────────┐
                               │  Temporal Workflow  │
                               │  (ML Training)     │
                               └────────┬───────────┘
                                        │
                                        ▼
                               ┌────────────────────┐
                               │    Event Bus        │
                               │ (temporal→dagster)  │
                               └────────┬───────────┘
                                        │
                                        ▼
Phase 2 (Dagster Deploy):
  temporal_completion_sensor → deploy_model
```

### Что демонстрирует

- `MockTemporalClient` — start_workflow, get_result, complete_workflow
- `MockEventBus` — двунаправленная шина (dagster↔temporal)
- **Fire & forget**: Dagster asset отправляет задачу в Temporal
- **Callback sensor**: опрашивает шину → `RunRequest` для deploy
- Полный E2E flow с моками

### Ключевой код

```python
# Dagster → Temporal (fire & forget)
@asset
def submit_to_temporal(normalized_data, temporal: TemporalResource):
    wf_id = temporal.start_ml_training({"model_type": "random_forest"})
    return {"workflow_id": wf_id, "status": "submitted"}

# Temporal → Dagster (callback через sensor)
@sensor(job=deploy_job)
def temporal_completion_sensor(context):
    result = event_bus.receive_dagster_result()
    if result is None:
        yield SkipReason("Нет завершённых workflows")
        return
    yield RunRequest(
        run_key=f"deploy-{result['workflow_id']}",
        run_config={"ops": {"deploy_model": {"config": result}}},
    )
```

---

## Структура модуля

```
dagster_examples/
├── __init__.py
├── README.md
├── ex01_assets_and_jobs/
│   ├── __init__.py
│   └── definitions.py          # Assets, Jobs, typed deps
├── ex02_resources_io/
│   ├── __init__.py
│   └── definitions.py          # Resources, IO Managers
├── ex03_sensors_queues/
│   ├── __init__.py
│   └── definitions.py          # Sensors, mock queue, callbacks
├── ex04_schedules_partitions/
│   ├── __init__.py
│   └── definitions.py          # Schedules, daily/static partitions
├── ex05_metadata_catalog/
│   ├── __init__.py
│   └── definitions.py          # Metadata, asset checks
├── ex06_temporal_integration/
│   ├── __init__.py
│   └── definitions.py          # Dagster + Temporal flow
└── tests/
    ├── __init__.py
    ├── test_ex01_assets.py
    ├── test_ex02_resources.py
    ├── test_ex03_sensors.py
    ├── test_ex04_schedules.py
    ├── test_ex05_metadata.py
    └── test_ex06_temporal.py
```

## Dagster vs Airflow — ключевые отличия

| Аспект | Airflow | Dagster |
|--------|---------|---------|
| **Абстракция** | DAG (задачи + порядок) | Assets (данные + зависимости) |
| **Тестирование** | Требует инфраструктуру | `materialize()` in-memory |
| **IO** | Привязан к операторам | Подменяемые IO Managers |
| **Sensors** | Занимают рабочий слот | Лёгкие, вызываются демоном |
| **Расписания** | Привязаны к DAG | Независимые от графа |
| **Метаданные** | Raw-логи | Структурированный журнал |
| **Каталог** | Нет | Asset Catalog с lineage |
| **Изоляция** | Монолит | Процессная изоляция |
| **Деплой** | Монолитный | Атомарный, независимый |

## Ссылки

- [Исходная статья на Habr](https://habr.com/ru/articles/867132/)
- [Dagster Documentation](https://docs.dagster.io/)
- [Temporal Documentation](https://docs.temporal.io/)
- [Dagster — Software-Defined Assets](https://docs.dagster.io/concepts/assets/software-defined-assets)
- [Dagster — Sensors](https://docs.dagster.io/concepts/partitions-schedules-sensors/sensors)
- [Dagster — Resources](https://docs.dagster.io/concepts/resources)
