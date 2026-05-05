# Temporal Examples — обзор возможностей durable execution

> Набор примеров по ключевым возможностям [Temporal](https://temporal.io/) — платформы для durable execution.

## Содержание

| Пример | Тема | Концепции Temporal |
|--------|------|-------------------|
| [ex01](#example-01--workflows--activities) | Workflows & Activities | `@workflow.defn`, `@activity.defn`, `RetryPolicy`, typed IO |
| [ex02](#example-02--activity-patterns) | Activity Patterns | `heartbeat()`, `is_cancelled()`, `ApplicationError`, timeouts |
| [ex03](#example-03--signals--queries) | Signals & Queries | `@workflow.signal`, `@workflow.query`, `wait_condition()` |
| [ex04](#example-04--child-workflows) | Child Workflows | `execute_child_workflow()`, `continue_as_new()` |
| [ex05](#example-05--saga-pattern) | Saga Pattern | Компенсирующие транзакции, стек откатов |
| [ex06](#example-06--timers--schedules) | Timers & Schedules | Durable `sleep()`, signal+timeout, billing cycles |

## Быстрый старт

```bash
# Установка
pip install temporalio

# Запуск всех тестов (in-memory, без Temporal server)
python -m pytest temporal_guide/tests/ -v

# Запуск конкретного примера
python -m pytest temporal_guide/tests/test_ex05_saga.py -v
```

> **Все тесты работают без внешнего Temporal сервера** — через `WorkflowEnvironment.start_local()`.

---

## Example 01 — Workflows & Activities

**Файл:** `ex01_workflows_basics/definitions.py`

### Концепция

Workflow — *durable function*: если процесс упадёт, Temporal восстановит состояние.
Activity — единица работы с side effects (IO, API calls).

### Сценарий: Order Processing

```
validate_order → charge_payment → ship_order → send_notification
```

### Ключевой код

```python
@workflow.defn
class OrderProcessingWorkflow:
    @workflow.run
    async def run(self, order: OrderInput) -> OrderResult:
        # Каждый шаг — activity с retry
        is_valid = await workflow.execute_activity(
            validate_order, order,
            start_to_close_timeout=timedelta(seconds=10),
            retry_policy=RetryPolicy(maximum_attempts=3),
        )
        payment = await workflow.execute_activity(charge_payment, order, ...)
        shipment = await workflow.execute_activity(ship_order, order, ...)
        return OrderResult(status=OrderStatus.COMPLETED)
```

---

## Example 02 — Activity Patterns

**Файл:** `ex02_activity_patterns/definitions.py`

### Heartbeat — отчёт о прогрессе

```python
@activity.defn
async def process_files(input: FileProcessingInput) -> FileProcessingResult:
    # Возобновление с последней позиции при retry
    start_index = 0
    if activity.info().heartbeat_details:
        start_index = activity.info().heartbeat_details[0]

    for i in range(start_index, len(input.file_paths)):
        if activity.is_cancelled():
            break  # Graceful shutdown
        process(input.file_paths[i])
        activity.heartbeat(i + 1)  # Прогресс для Temporal
```

### Non-Retryable Errors

```python
raise ApplicationError("Bad Request", type="BadRequest", non_retryable=True)
# Temporal НЕ будет retry → workflow получит ошибку сразу
```

---

## Example 03 — Signals & Queries

**Файл:** `ex03_signals_queries/definitions.py`

### Сценарий: Approval Workflow

```
Submit → wait_condition() ←── signal(approve/reject)
                          ←── query(get_status)
```

### Ключевой код

```python
@workflow.defn
class ApprovalWorkflow:
    @workflow.signal
    async def approve(self, approver: str):
        self._decision = ApprovalDecision(approved=True, approver=approver)

    @workflow.query
    def get_status(self) -> str:
        return self._status.value

    @workflow.run
    async def run(self, request: ApprovalRequest) -> ApprovalResult:
        # Durable wait — переживает перезапуски
        await workflow.wait_condition(
            lambda: self._decision is not None,
            timeout=timedelta(hours=24),
        )
```

### Использование в тестах

```python
handle = await client.start_workflow(ApprovalWorkflow.run, request, ...)
await handle.signal(ApprovalWorkflow.approve, args=["manager", "OK"])
status = await handle.query(ApprovalWorkflow.get_status)
result = await handle.result()
```

---

## Example 04 — Child Workflows

**Файл:** `ex04_child_workflows/definitions.py`

### Сценарий: Batch Processing

```
BatchProcessingWorkflow (parent)
  ├── ChunkProcessingWorkflow (child 0)
  ├── ChunkProcessingWorkflow (child 1)
  └── ChunkProcessingWorkflow (child 2)
```

### Continue-As-New

```python
@workflow.run
async def run(self, state: ContinueAsNewState) -> BatchResult:
    batch = state.remaining_items[:3]
    # ... process batch ...

    if state.remaining_items[3:]:
        # Перезапуск: новый workflow, чистая история
        workflow.continue_as_new(ContinueAsNewState(
            remaining_items=state.remaining_items[3:],
            already_processed=state.already_processed + len(batch),
        ))
```

---

## Example 05 — Saga Pattern

**Файл:** `ex05_saga_compensation/definitions.py`

### Сценарий: Trip Booking

```
book_flight ──→ book_hotel ──→ book_car ──→ charge_customer
     ↓               ↓             ↓
cancel_flight   cancel_hotel   cancel_car    ← compensations
```

### Ключевой код

```python
compensations = []
try:
    flight = await workflow.execute_activity(book_flight, ...)
    compensations.append((cancel_flight, [flight.confirmation_id]))

    hotel = await workflow.execute_activity(book_hotel, ...)
    compensations.append((cancel_hotel, [hotel.confirmation_id]))

    # Ошибка здесь → откатываем hotel, затем flight
    await workflow.execute_activity(charge_customer, ...)
except Exception:
    for comp_fn, comp_args in reversed(compensations):
        await workflow.execute_activity(comp_fn, args=comp_args, ...)
```

---

## Example 06 — Timers & Schedules

**Файл:** `ex06_timers_schedules/definitions.py`

### Сценарий: Subscription Lifecycle

```
Trial (7 days) → Reminder → Billing Cycle × 12 → Expired
                     ↑ cancel_subscription signal → Cancelled
```

### Durable Sleep

```python
# Этот sleep переживает перезапуски worker'а!
await workflow.sleep(timedelta(days=30))

# Signal + timeout pattern
try:
    await workflow.wait_condition(
        lambda: self._cancelled,
        timeout=timedelta(days=30),  # Billing cycle
    )
except TimeoutError:
    pass  # Прошёл месяц → charge
```

---

## Структура модуля

```
temporal_guide/
├── __init__.py
├── README.md
├── temporal_tutorial.md           # Полный учебник (лекции + паттерны)
├── ex01_workflows_basics/
│   ├── __init__.py
│   └── definitions.py          # Workflows, Activities, typed IO
├── ex02_activity_patterns/
│   ├── __init__.py
│   └── definitions.py          # Heartbeat, retry, cancellation
├── ex03_signals_queries/
│   ├── __init__.py
│   └── definitions.py          # Signals, Queries, wait_condition
├── ex04_child_workflows/
│   ├── __init__.py
│   └── definitions.py          # Child workflows, continue-as-new
├── ex05_saga_compensation/
│   ├── __init__.py
│   └── definitions.py          # Saga pattern, compensations
├── ex06_timers_schedules/
│   ├── __init__.py
│   └── definitions.py          # Durable timers, subscription
└── tests/
    ├── __init__.py
    ├── test_ex01_workflows.py
    ├── test_ex02_activities.py
    ├── test_ex03_signals.py
    ├── test_ex04_child.py
    ├── test_ex05_saga.py
    └── test_ex06_timers.py
```

## Temporal — ключевые концепции

| Концепция | Описание |
|-----------|----------|
| **Workflow** | Durable function — переживает сбои, детерминирована |
| **Activity** | Единица работы с side effects (IO, API, DB) |
| **Signal** | Асинхронное событие в running workflow |
| **Query** | Синхронный запрос состояния (read-only) |
| **Timer** | Durable sleep — переживает перезапуски worker |
| **Child Workflow** | Вложенный workflow со своей историей |
| **Continue-As-New** | Перезапуск с чистой историей |
| **Saga** | Паттерн компенсаций для distributed transactions |
| **Retry Policy** | Автоматический retry с backoff |
| **Heartbeat** | Отчёт о прогрессе + resume при retry |

## Ссылки

- [Temporal Documentation](https://docs.temporal.io/)
- [Temporal Python SDK](https://github.com/temporalio/sdk-python)
- [Temporal Samples (Python)](https://github.com/temporalio/samples-python)
- [Saga Pattern](https://microservices.io/patterns/data/saga.html)
