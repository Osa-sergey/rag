# Часть V. Интерактивность и время

> Signals/Queries/Updates делают workflow интерактивным. Durable timers и Schedules — управляют долгоживущими процессами.

**Содержание**
9. [Signals & Queries](#9-signals--queries)
10. [Таймеры, cron и долгоживущие процессы](#10-таймеры-cron-и-долгоживущие-процессы)

**Дополнительные примеры в этой папке**
- [examples/update_handler.py](examples/update_handler.py) — `@workflow.update` (атомарная операция read-modify-write).
- [examples/aggregator_signal_with_start.py](examples/aggregator_signal_with_start.py) — паттерн «один workflow на клиента, копит события через signal-with-start».

**Базовые примеры из репозитория** (тоже в этой части курса)
- [ex03_signals_queries/](../ex03_signals_queries/) — approval workflow, `wait_condition`, `query`.
- [ex06_timers_schedules/](../ex06_timers_schedules/) — subscription lifecycle, durable sleep, signal+timer race.

---

## 9. Signals & Queries

### 9.1 Signal — асинхронный command

Signal — способ отправить событие в running workflow извне. Workflow видит signal как изменение своего состояния.

```python
@workflow.defn
class ApprovalWorkflow:
    def __init__(self) -> None:
        self._decision: ApprovalDecision | None = None

    @workflow.signal
    async def approve(self, approver: str) -> None:
        self._decision = ApprovalDecision(approved=True, approver=approver)

    @workflow.run
    async def run(self, request: ApprovalRequest) -> ApprovalResult:
        await workflow.wait_condition(
            lambda: self._decision is not None,
            timeout=timedelta(hours=24),
        )
        return ApprovalResult(decision=self._decision)
```

Отправка signal:

```python
handle = client.get_workflow_handle("approval-42")
await handle.signal(ApprovalWorkflow.approve, "manager-1")
```

### 9.2 Query — синхронный read

```python
@workflow.query
def get_status(self) -> str:
    return self._status
```

```python
status = await handle.query(ApprovalWorkflow.get_status)
```

> Query НЕ должен менять состояние. Иначе при replay Temporal обнаружит расхождение.

### 9.3 Signal-with-start

Шаблон: «если нет workflow — создай и сразу пошли signal»:

```python
await client.start_workflow(
    OrderWorkflow.run, OrderInput(...),
    id="order-42",
    task_queue="orders",
    start_signal="add_item",
    start_signal_args=[Item(...)],
)
```

→ Реализация агрегатора: [examples/aggregator_signal_with_start.py](examples/aggregator_signal_with_start.py).

### 9.4 wait_condition — durable wait

```python
await workflow.wait_condition(
    lambda: self.received_count >= 5 or self.cancelled,
    timeout=timedelta(hours=12),
)
```

Worker не блокируется — лямбда вызывается каждый раз, когда что-то меняет состояние workflow.

### 9.5 Update — гибрид signal + query

`@workflow.update` — атомарная операция, сочетающая запись и возврат результата:

```python
@workflow.update
async def add_item(self, item: Item) -> CartTotal:
    self.items.append(item)
    return CartTotal(amount=sum(i.price for i in self.items))
```

Клиент получает результат сразу после применения update. → [examples/update_handler.py](examples/update_handler.py).

---

## 10. Таймеры, cron и долгоживущие процессы

### 10.1 Durable sleep

```python
await workflow.sleep(timedelta(days=30))
```

Это не блокирует worker — таймер живёт в Temporal Server, через 30 дней workflow получит событие.

### 10.2 Pattern: timer + signal race

```python
@workflow.defn
class TrialWorkflow:
    def __init__(self) -> None:
        self._cancelled = False

    @workflow.signal
    def cancel(self) -> None:
        self._cancelled = True

    @workflow.run
    async def run(self, user_id: str) -> str:
        try:
            await workflow.wait_condition(
                lambda: self._cancelled,
                timeout=timedelta(days=14),
            )
            return "cancelled"
        except asyncio.TimeoutError:
            await workflow.execute_activity(charge_subscription, user_id, ...)
            return "converted"
```

### 10.3 Cron-like workflows

Schedules (Temporal 1.18+) — отдельная сущность с собственным API: пауза, ручной trigger, изменение интервала.

```python
from temporalio.client import (
    Schedule, ScheduleActionStartWorkflow, ScheduleSpec, ScheduleIntervalSpec
)

await client.create_schedule(
    "daily-reports",
    Schedule(
        action=ScheduleActionStartWorkflow(
            DailyReportWorkflow.run,
            id="daily-report",
            task_queue="reports",
        ),
        spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=timedelta(days=1))]),
    ),
)
```

### 10.4 Continue-as-new — для бесконечных циклов

```python
@workflow.defn
class CounterWorkflow:
    @workflow.run
    async def run(self, count: int) -> None:
        for _ in range(1000):
            await workflow.sleep(timedelta(minutes=1))
            count += 1
        workflow.continue_as_new(count)
```

---

**← Назад:** [Часть IV — Паттерны надёжности](../part4_reliability_patterns/README.md) | **→ Дальше:** [Часть VI — Продвинутые темы](../part6_advanced/README.md)
