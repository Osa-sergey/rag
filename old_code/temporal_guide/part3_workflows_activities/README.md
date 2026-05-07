# Часть III. Workflows & Activities

> Главное правило (детерминизм), таймауты, heartbeat и паттерны параллелизма.

**Содержание**
5. [Workflow и детерминизм](#5-workflow-и-детерминизм)
6. [Activity — единица работы с side-effects](#6-activity--единица-работы-с-side-effects)
7. [Асинхронность, fan-out / fan-in](#7-асинхронность-fan-out--fan-in)

**Дополнительные примеры в этой папке**
- [examples/determinism_violations.py](examples/determinism_violations.py) — что именно ломает workflow при replay; правильные альтернативы.
- [examples/parallel_activities.py](examples/parallel_activities.py) — fan-out/fan-in с `asyncio.gather`, ограничение конкурентности через `Semaphore`, first-completed pattern. Тестируется через `WorkflowEnvironment`.

**Базовые примеры из репозитория** (тоже в этой части курса)
- [ex01_workflows_basics/](../ex01_workflows_basics/) — order processing, retry policy, typed IO.
- [ex02_activity_patterns/](../ex02_activity_patterns/) — heartbeat, cancellation, `ApplicationError`.

---

## 5. Workflow и детерминизм

### 5.1 Главное правило

> **Код workflow должен быть детерминированным.**

Причина — replay. Когда worker падает и поднимается, Temporal проигрывает историю событий и сравнивает её с тем, что генерирует ваш код. Если вы вставите `random.random()` или `datetime.now()` — на replay получится другое значение, и Temporal заматит **non-determinism error**.

### 5.2 Что нельзя делать в workflow

| Запрещено | Почему | Вместо этого |
|-----------|--------|--------------|
| `random.random()` | Разные значения при replay | `workflow.random()` (seed из истории) |
| `datetime.now()` | Не детерминировано | `workflow.now()` |
| `time.sleep()` | Блокирует worker | `await workflow.sleep(...)` |
| `requests.get()`, `db.query()` | I/O в workflow ломает replay | Переносить в activity |
| `threading`, обычный asyncio file I/O | Не детерминировано | Activities |
| `os.environ`, чтение файлов | Может меняться | Activity или параметр |
| `uuid.uuid4()` | Разные значения | `workflow.uuid4()` |
| `set` обход без сортировки | Порядок может меняться | `sorted(...)` |

→ Демонстрация и правильные замены: [examples/determinism_violations.py](examples/determinism_violations.py).

### 5.3 Что можно

- Переменные, классы, dataclasses
- `await` на activity, child workflow, sleep, signal/condition
- `asyncio.gather` (через workflow-event-loop)
- Логика, циклы, исключения

### 5.4 Workflow как state machine

Полезная ментальная модель: workflow — это state machine, а activities — переходы. Состояние хранится в полях класса workflow и автоматически восстанавливается через replay.

```python
@workflow.defn
class OrderWorkflow:
    def __init__(self) -> None:
        self.status: str = "created"
        self.payment_id: str | None = None

    @workflow.run
    async def run(self, order: OrderInput) -> OrderResult:
        await workflow.execute_activity(validate_order, order, ...)
        self.status = "validated"

        self.payment_id = await workflow.execute_activity(charge_payment, order, ...)
        self.status = "paid"
        ...
```

### 5.5 Sandbox

Python SDK по умолчанию исполняет workflow в изолированном sandbox: подменяет «опасные» модули (`time`, `random`, `requests`) и кидает ошибку при попытке использования. Безопасные импорты заворачивайте в `workflow.unsafe.imports_passed_through()`:

```python
with workflow.unsafe.imports_passed_through():
    from .activities import charge_payment
    from .types import OrderInput, OrderResult
```

---

## 6. Activity — единица работы с side-effects

### 6.1 Что такое activity

Activity — обычная Python функция (sync или async), которая делает «грязную» работу: ходит в БД, дёргает API, читает файлы. В отличие от workflow, activity:
- может быть недетерминированной;
- может быть прерванной (cancellation, timeout) и перезапущенной;
- может рапортовать прогресс через heartbeat.

```python
@activity.defn
async def charge_payment(order: OrderInput) -> PaymentResult:
    response = await stripe_client.charge(
        amount=order.amount,
        idempotency_key=f"order-{order.id}",  # обязательно!
    )
    return PaymentResult(charge_id=response.id)
```

### 6.2 Таймауты — три ручки, которые надо знать

```python
await workflow.execute_activity(
    charge_payment,
    order,
    schedule_to_close_timeout=timedelta(minutes=10),  # общий бюджет
    start_to_close_timeout=timedelta(minutes=2),       # один attempt
    heartbeat_timeout=timedelta(seconds=30),           # «тихая» activity = upadla
    schedule_to_start_timeout=timedelta(seconds=60),   # ожидание worker
)
```

| Таймаут | Когда срабатывает | Когда выставлять |
|---------|-------------------|------------------|
| `schedule_to_close` | Общий дедлайн с момента scheduling до успешного завершения (со всеми retry) | Бизнес-дедлайн (SLA) |
| `start_to_close` | Один attempt | По 99-перцентилю операции |
| `heartbeat` | Между двумя heartbeat | Для долгих activity (>30 c) |
| `schedule_to_start` | Activity не подобрана worker'ом | Защита от перегруза очереди |

> **Эмпирическое правило:** всегда выставлять `start_to_close_timeout` явно.

### 6.3 Heartbeat — long-running activities

```python
@activity.defn
async def process_files(input: FileProcessingInput) -> FileProcessingResult:
    start_index = 0
    if activity.info().heartbeat_details:
        start_index = activity.info().heartbeat_details[0]

    for i in range(start_index, len(input.file_paths)):
        if activity.is_cancelled():
            break
        process(input.file_paths[i])
        activity.heartbeat(i + 1)  # сохраняем прогресс
```

→ Полный пример: [ex02_activity_patterns/](../ex02_activity_patterns/).

### 6.4 Retryable vs non-retryable

```python
from temporalio.exceptions import ApplicationError

@activity.defn
async def validate_order(order: OrderInput) -> bool:
    if order.amount < 0:
        raise ApplicationError("Negative amount", type="ValidationError",
                               non_retryable=True)
    return True
```

### 6.5 Local activities

Для очень коротких операций (валидация, расчёт) — `execute_local_activity` без записи в history каждого attempt. С осторожностью: при переезде workflow между worker'ами local activity проиграется заново.

---

## 7. Асинхронность, fan-out / fan-in

### 7.1 Параллельные activity

```python
profile, orders, recs = await asyncio.gather(
    workflow.execute_activity(fetch_profile, user_id, ...),
    workflow.execute_activity(fetch_orders, user_id, ...),
    workflow.execute_activity(fetch_recommendations, user_id, ...),
)
```

### 7.2 Fan-out / fan-in

```python
futures = [workflow.execute_activity(process_item, item, ...) for item in items]
results = await asyncio.gather(*futures, return_exceptions=True)
```

### 7.3 Ограничение конкурентности (bulkhead на уровне workflow)

```python
sem = asyncio.Semaphore(10)

async def with_limit(item: Item) -> Result:
    async with sem:
        return await workflow.execute_activity(process_item, item, ...)

results = await asyncio.gather(*(with_limit(i) for i in items))
```

### 7.4 First-completed pattern

```python
done, pending = await workflow.wait(
    [asyncio.create_task(workflow.execute_activity(query_dc1, ...)),
     asyncio.create_task(workflow.execute_activity(query_dc2, ...))],
    return_when=asyncio.FIRST_COMPLETED,
)
for task in pending:
    task.cancel()
result = done.pop().result()
```

→ Все три паттерна в работающем виде: [examples/parallel_activities.py](examples/parallel_activities.py).

---

**← Назад:** [Часть II — Знакомство с Temporal](../part2_temporal_intro/README.md) | **→ Дальше:** [Часть IV — Паттерны надёжности](../part4_reliability_patterns/README.md)
