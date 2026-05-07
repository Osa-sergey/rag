# Часть VI. Продвинутые темы

> Versioning, saga со стеком компенсаций, child workflows, continue-as-new.

**Содержание**
11. [Versioning и безопасные миграции](#11-versioning-и-безопасные-миграции)
12. [Saga, child workflows, continue-as-new](#12-saga-child-workflows-continue-as-new)

**Дополнительные примеры в этой папке**
- [examples/versioning_patched.py](examples/versioning_patched.py) — `workflow.patched()` и `deprecate_patch()` на boundary между v1 и v2.
- [examples/replayer_check.py](examples/replayer_check.py) — `Replayer.replay_workflow_history` для CI: ловим non-determinism до деплоя.

**Базовые примеры из репозитория** (тоже в этой части курса)
- [ex04_child_workflows/](../ex04_child_workflows/) — batch processing с child workflows и continue-as-new.
- [ex05_saga_compensation/](../ex05_saga_compensation/) — trip booking saga со стеком компенсаций.

---

## 11. Versioning и безопасные миграции

### 11.1 Проблема

Workflow живёт неделями. За это время вы хотите изменить логику. Но replay требует, чтобы новый код давал ту же последовательность команд, что и старый — иначе non-determinism error.

### 11.2 Подходы

#### A. workflow.patched — для условного ветвления

```python
@workflow.run
async def run(self, ...) -> ...:
    if workflow.patched("v2-validation"):
        # новый код — для новых workflow и для старых, дошедших сюда после деплоя
        await workflow.execute_activity(new_validation, ...)
    else:
        # старый код — для workflow, которые УЖЕ прошли эту точку до деплоя
        await workflow.execute_activity(old_validation, ...)
```

После того, как все «старые» workflow завершились, можно заменить на `workflow.deprecate_patch("v2-validation")` и в следующем релизе убрать ветку.

→ Демонстрация: [examples/versioning_patched.py](examples/versioning_patched.py).

#### B. Worker Versioning (Temporal 1.21+)

Альтернативный подход: каждый worker регистрируется с **build ID**, server маршрутизирует workflow на ту версию worker, которая совместима. Подробнее в [официальных доках по worker versioning](https://docs.temporal.io/workers#worker-versioning).

#### C. Новые workflow типы

Самое простое — для значительных изменений завести `OrderWorkflowV2` и роутить новые запросы на него. Старые доедут на старом коде.

### 11.3 Чек-лист безопасных изменений

| Изменение | Безопасно? | Что использовать |
|-----------|------------|------------------|
| Добавить новый параметр activity (с default) | Да | — |
| Добавить новый шаг **после** уже выполненного | Да | — |
| Изменить порядок activity, которые **могут быть выполнены** | Нет | `patched()` |
| Удалить activity, которая выполнялась | Нет | `patched()` или новый workflow type |
| Сменить тип возвращаемого значения activity | Опасно | Versioning + миграция данных |
| Поменять signature signal | Опасно | Новый signal с новым именем |

### 11.4 Replayer в CI

Чтобы ловить non-determinism до деплоя, в CI прогоняют исторические workflow на новом коде через `Replayer`:

```python
from temporalio.worker import Replayer

await Replayer(workflows=[OrderWorkflow]).replay_workflow_history(history_json)
```

→ Скелет CI-проверки: [examples/replayer_check.py](examples/replayer_check.py).

---

## 12. Saga, child workflows, continue-as-new

### 12.1 Saga через стек компенсаций

Каноничная реализация saga в Temporal — стек компенсаций:

```python
@workflow.defn
class TripBookingWorkflow:
    @workflow.run
    async def run(self, req: TripRequest) -> TripResult:
        compensations: list[tuple[Callable, list[Any]]] = []
        try:
            flight = await workflow.execute_activity(book_flight, req, ...)
            compensations.append((cancel_flight, [flight.confirmation_id]))

            hotel = await workflow.execute_activity(book_hotel, req, ...)
            compensations.append((cancel_hotel, [hotel.confirmation_id]))

            await workflow.execute_activity(charge_customer, req, ...)
            return TripResult(status="confirmed")
        except Exception:
            for comp_fn, args in reversed(compensations):
                try:
                    await workflow.execute_activity(
                        comp_fn, args=args,
                        retry_policy=RetryPolicy(maximum_attempts=10),
                        ...
                    )
                except Exception as ce:
                    workflow.logger.error("compensation failed", error=ce)
            raise
```

Замечания:
- Компенсации тоже могут падать → у них **долгий retry** (часы), но не unbounded.
- Если компенсация в принципе не может выполниться, workflow застрянет в `failed_compensation` — тогда нужен ручной разбор.

→ Полный рабочий пример: [ex05_saga_compensation/](../ex05_saga_compensation/).

### 12.2 Child workflows

Зачем нужны:
- **Изоляция history**: parent остаётся компактным.
- **Reusability**: child можно запускать и снаружи (signal-with-start).
- **Параллелизм с retention**: каждый child — независимая retention policy.
- **Versioning**: parent и child версионируются независимо.

```python
result = await workflow.execute_child_workflow(
    SubProcessWorkflow.run, args,
    id=f"sub-{parent_id}-{i}",
    task_queue="subs",
    parent_close_policy=workflow.ParentClosePolicy.TERMINATE,
)
```

`parent_close_policy`:
- `TERMINATE` — закрытие parent → принудительно завершает child (по умолчанию).
- `ABANDON` — child живёт независимо (см. graceful degradation в [Части IV](../part4_reliability_patterns/README.md)).
- `REQUEST_CANCEL` — graceful cancellation child'а.

→ Полный рабочий пример: [ex04_child_workflows/](../ex04_child_workflows/).

### 12.3 Continue-as-new

Используется для:
- Долгих циклов (cron-like, polling).
- Накопления событий без раздувания history.

```python
@workflow.run
async def run(self, state: AggregatorState) -> None:
    while len(state.events) < 1000:
        await workflow.wait_condition(lambda: self._buffer)
        state.events.extend(self._buffer)
        self._buffer.clear()

    await workflow.execute_activity(flush_to_warehouse, state.events, ...)
    workflow.continue_as_new(AggregatorState(events=[]))
```

---

**← Назад:** [Часть V — Интерактивность и время](../part5_interactivity_time/README.md) | **→ Дальше:** [Часть VII — Production](../part7_production/README.md)
