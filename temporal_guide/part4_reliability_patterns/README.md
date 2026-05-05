# Часть IV. Паттерны надёжности

> Сердцевина курса: классические resilience-паттерны и их выражение в Temporal-Python.

**Содержание**
8. [Паттерны надёжности](#8-паттерны-надёжности)
   - [8.1 Retry](#81-retry)
   - [8.2 Timeout](#82-timeout)
   - [8.3 Circuit Breaker](#83-circuit-breaker)
   - [8.4 Bulkhead](#84-bulkhead)
   - [8.5 Graceful Degradation](#85-graceful-degradation)
   - [8.6 Сводная таблица](#86-сводная-таблица-паттернов-и-temporal-api)

**Дополнительные примеры в этой папке**
- [examples/retry_policy_demo.py](examples/retry_policy_demo.py) — `RetryPolicy` с экспоненциальным backoff и `non_retryable_error_types`; считаем attempts.
- [examples/circuit_breaker.py](examples/circuit_breaker.py) — мини-реализация breaker (closed/open/half-open) на чистом Python + использование внутри activity.
- [examples/bulkhead_task_queues.py](examples/bulkhead_task_queues.py) — два worker'а на разных task queue, демонстрация изоляции.
- [examples/graceful_degradation.py](examples/graceful_degradation.py) — fallback после retry, feature-flag через signal, defer через child workflow с `ABANDON`.

---

## 8. Паттерны надёжности

В этой главе — самостоятельный раздел про классические паттерны устойчивости (resilience). Сначала лекционный материал, затем — как именно паттерн реализуется в Temporal-Python.

### 8.1 Retry

#### Концепция

**Retry** — повторная попытка операции при сбое. Кажется тривиальным, но в распределённых системах правильный retry — это:
- **Backoff** — увеличивающаяся задержка (1с → 2с → 4с → 8с). Без backoff retry превращается в DDoS своих же сервисов.
- **Jitter** — случайное смещение, чтобы группа retry-клиентов не синхронизировалась.
- **Cap (max interval)** — потолок, иначе backoff уходит в часы.
- **Maximum attempts** или **deadline** — иначе retry вечен.
- **Идемпотентность** — без неё retry создаёт дубли.
- **Селективность** — retry имеет смысл только для transient ошибок.

#### Анти-паттерн: ручной retry в обычном коде

```python
# Плохо: при падении процесса retry потеряется, состояние не durable
for attempt in range(5):
    try:
        return await stripe.charge(amount, key=order_id)
    except StripeError:
        await asyncio.sleep(2 ** attempt)
```

#### Temporal: retry policy на уровне activity

```python
from datetime import timedelta
from temporalio.common import RetryPolicy

await workflow.execute_activity(
    charge_payment,
    order,
    start_to_close_timeout=timedelta(seconds=30),
    retry_policy=RetryPolicy(
        initial_interval=timedelta(seconds=1),
        maximum_interval=timedelta(seconds=60),
        backoff_coefficient=2.0,
        maximum_attempts=10,
        non_retryable_error_types=["ValidationError", "AuthError"],
    ),
)
```

Что Temporal даёт сверху:
- Retry **переживает падение worker** (информация хранится в history).
- Между retry worker не блокируется — просто ждёт от сервера новый task.
- Каждый attempt видно в Web UI.
- `maximum_attempts=0` = бесконечно (и это безопасно, т.к. ничего не висит).

#### Когда retry неуместен

- 4xx ошибки на API (кроме 408, 429): retry не поможет.
- Логические ошибки (валидация, доступы): кидайте `non_retryable=True`.
- Не идемпотентные операции без идемпотентного ключа: дубли в БД.

→ Рабочий пример с подсчётом attempts: [examples/retry_policy_demo.py](examples/retry_policy_demo.py).

### 8.2 Timeout

#### Концепция

Без таймаута клиент будет ждать ответа бесконечно — и удерживать соединения, потоки, память. Таймаут — это **дедлайн на ожидание**, после которого мы признаём операцию неуспешной и идём дальше (retry, fallback, ошибка).

Эмпирические правила:
- **Каждый сетевой вызов должен иметь таймаут.**
- Таймаут вызывающего ≥ таймаута вызываемого + сетевой запас.
- Различайте connect-timeout и read-timeout.

#### Темпоральные таймауты

```python
await workflow.execute_activity(
    fetch_user, user_id,
    schedule_to_close_timeout=timedelta(minutes=2),  # бизнес-дедлайн
    start_to_close_timeout=timedelta(seconds=10),    # один вызов
    heartbeat_timeout=timedelta(seconds=30),         # для long-running
)
```

#### Workflow execution timeouts

```python
await client.start_workflow(
    OrderWorkflow.run, order,
    id=f"order-{order.id}",
    task_queue="orders",
    execution_timeout=timedelta(days=7),  # SLA на всё
    run_timeout=timedelta(hours=1),       # один run (без continue-as-new)
    task_timeout=timedelta(seconds=10),   # один workflow task
)
```

#### Cooperative cancellation

```python
@activity.defn
async def long_job() -> None:
    for chunk in chunks:
        if activity.is_cancelled():
            await save_checkpoint()
            raise asyncio.CancelledError()
        await process(chunk)
        activity.heartbeat()
```

### 8.3 Circuit Breaker

#### Концепция

> Circuit breaker — это автомат защиты от каскадного отказа. Когда downstream начинает «мигать», breaker открывается и **быстро отказывает локально**, не отправляя запросы дальше. Через какое-то время breaker «приоткрывается» и пробует один тестовый запрос.

Состояния:

```
        N failures               timeout                success
CLOSED ─────────────► OPEN ──────────────► HALF_OPEN ─────────► CLOSED
   ▲                                          │
   │              failure                     │
   └──────────────────────────────────────────┘
```

| Состояние | Что делает |
|-----------|-----------|
| **Closed** | Пропускает запросы. Считает ошибки. |
| **Open** | Сразу отказывает (без сетевого вызова). По таймауту → Half-Open. |
| **Half-Open** | Пробует один запрос. Успех → Closed, провал → Open. |

#### Чем отличается от retry

- **Retry**: пытаемся ещё раз, надеясь на успех.
- **Circuit breaker**: на уровне *системы*, защищает downstream от лавины и upstream от ожиданий.

Их часто сочетают: retry внутри одного запроса, breaker — на пуле запросов.

#### Реализация в activity на Python

В Python — библиотеки `pybreaker` или `purgatory`. Breaker логически **per-process** (per worker), не per-workflow, поэтому его место — в коде activity:

```python
import pybreaker
from temporalio import activity
from temporalio.exceptions import ApplicationError

stripe_breaker = pybreaker.CircuitBreaker(fail_max=5, reset_timeout=30)

@activity.defn
async def charge_payment(order: OrderInput) -> PaymentResult:
    try:
        return await stripe_breaker.call_async(
            stripe.charge, amount=order.amount,
            idempotency_key=f"order-{order.id}",
        )
    except pybreaker.CircuitBreakerError as e:
        raise ApplicationError("Stripe circuit open", type="UpstreamUnavailable") from e
```

Логика:
- Breaker открывается → activity бросает `UpstreamUnavailable`.
- Temporal видит retryable ошибку → ставит retry с backoff.
- Через 30 секунд breaker полуоткрывается → следующий retry попадёт в Stripe и либо закроет breaker, либо снова откроет.

В итоге **Temporal даёт длинный backoff на уровне retry, а breaker — короткий fail-fast на уровне worker**. Они дополняют друг друга.

→ Реализация breaker без внешних зависимостей: [examples/circuit_breaker.py](examples/circuit_breaker.py).

#### Альтернатива — circuit breaker в workflow

Иногда удобно вести «бизнес-уровневый» breaker прямо в workflow: например, если 3 заказа подряд упали по платежу, заблокировать клиента на час. Это уже не классический breaker, а скорее saga-логика.

### 8.4 Bulkhead

#### Концепция

Назван по корабельным переборкам. Идея: **разделить ресурсы на изолированные «отсеки»**, чтобы перегрузка одного не утопила всё судно.

Канонический пример: один пул HTTP-соединений на 100 коннектов. Один медленный downstream держит запросы → весь пул занят → каскад. Решение — отдельный пул на каждого downstream.

#### Bulkhead в Temporal

В Temporal bulkhead реализуется через **отдельные task queue**:

```python
worker_payments = Worker(
    client, task_queue="payments",
    activities=[charge_payment, refund_payment],
    max_concurrent_activities=20,
)

worker_email = Worker(
    client, task_queue="emails",
    activities=[send_email],
    max_concurrent_activities=200,
)
```

В workflow указываем нужную очередь:

```python
await workflow.execute_activity(charge_payment, order, task_queue="payments", ...)
await workflow.execute_activity(send_email,    payload, task_queue="emails", ...)
```

#### Параметры конкурентности worker'а

```python
Worker(
    client,
    task_queue="payments",
    workflows=[OrderWorkflow],
    activities=[charge_payment],
    max_concurrent_activities=20,
    max_concurrent_workflow_tasks=100,
    max_concurrent_local_activities=20,
    max_activities_per_second=50.0,
    max_task_queue_activities_per_second=200.0,
)
```

#### Bulkhead на уровне семафора

```python
db_semaphore = asyncio.Semaphore(10)

@activity.defn
async def query_legacy(q: str) -> Result:
    async with db_semaphore:
        return await legacy_db.query(q)
```

→ Демонстрация двух изолированных queue: [examples/bulkhead_task_queues.py](examples/bulkhead_task_queues.py).

### 8.5 Graceful Degradation

#### Концепция

> **Graceful degradation** — способность системы продолжать работу с урезанной функциональностью, когда часть зависимостей деградирует.

Это не «всё упало или всё работает», а спектр:
- Recommendations API недоступен → отдаём дефолтную сетку товаров.
- Search latency деградировал → отдаём кэшированный результат.
- Email-провайдер мёртв → ставим в очередь, отправим позже.
- Платёж не прошёл → создаём заказ в статусе `pending_payment`.

Ключевые приёмы:
- **Fallback** на дефолт/кэш.
- **Feature flags** для отключения «необязательных» фич.
- **Stale-while-revalidate**: показать старое, обновить в фоне.
- **Defer**: отложить, не блокировать пользовательский путь.

#### Реализация в Temporal

##### Fallback после исчерпания retry

```python
@workflow.defn
class OrderRecommendationWorkflow:
    @workflow.run
    async def run(self, user_id: str) -> list[Item]:
        try:
            return await workflow.execute_activity(
                fetch_personalized_recs, user_id,
                start_to_close_timeout=timedelta(seconds=2),
                retry_policy=RetryPolicy(maximum_attempts=2),
            )
        except ActivityError:
            return await workflow.execute_activity(
                fetch_default_recs,
                start_to_close_timeout=timedelta(seconds=1),
            )
```

##### Defer через child workflow

```python
await workflow.execute_activity(charge_payment, order, ...)  # критично

await workflow.start_child_workflow(
    SendReceiptEmailWorkflow.run, order,
    parent_close_policy=workflow.ParentClosePolicy.ABANDON,    # fire-and-forget
)
```

##### Feature flag через signal

```python
@workflow.defn
class DegradableWorkflow:
    def __init__(self) -> None:
        self.use_premium_path = True

    @workflow.signal
    def disable_premium(self) -> None:
        self.use_premium_path = False

    @workflow.run
    async def run(self, ...) -> Result:
        if self.use_premium_path:
            try:
                return await workflow.execute_activity(premium_path, ...)
            except ActivityError:
                pass
        return await workflow.execute_activity(default_path, ...)
```

→ Все три приёма в одном файле: [examples/graceful_degradation.py](examples/graceful_degradation.py).

### 8.6 Сводная таблица паттернов и Temporal-API

| Паттерн | Назначение | Где реализовать |
|---------|-----------|-----------------|
| Retry | Восстановиться после transient ошибки | `RetryPolicy` на activity / workflow |
| Timeout | Дедлайн на ожидание | `start_to_close_timeout`, `heartbeat_timeout`, `execution_timeout` |
| Circuit Breaker | Защитить downstream и upstream | `pybreaker` внутри activity + business breaker в workflow |
| Bulkhead | Изоляция ресурсов | Отдельные task queues + `max_concurrent_*` |
| Graceful Degradation | Fallback + defer | `try/except` в workflow, child workflow с `ABANDON` |

> **Главная мысль**: Temporal даёт «коробочную» поддержку retry и timeout, но circuit breaker, bulkhead и graceful degradation остаются на стороне разработчика — Temporal лишь предоставляет хорошие первичные примитивы (отдельные queue, retryable activity, child workflows), на которых эти паттерны строятся.

---

**← Назад:** [Часть III — Workflows & Activities](../part3_workflows_activities/README.md) | **→ Дальше:** [Часть V — Интерактивность и время](../part5_interactivity_time/README.md)
