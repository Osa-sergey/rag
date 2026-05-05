# Часть I. Лекции — почему распределённые системы ломаются

> Вводная лекция курса. Здесь мы не пишем Temporal-код, а собираем модель мира, в которой Temporal становится осмысленным инструментом.

**Содержание**
1. [Природа сбоев в распределённых системах](#1-природа-сбоев-в-распределённых-системах)
2. [Идемпотентность, exactly-once и event sourcing](#2-идемпотентность-exactly-once-и-event-sourcing)

**Дополнительные примеры в этой папке**
- [examples/idempotency_demo.py](examples/idempotency_demo.py) — идемпотентный and неидемпотентный обработчик платежа без Temporal.
- [examples/saga_choreography_vs_orchestration.py](examples/saga_choreography_vs_orchestration.py) — наивная reализация saga «руками» (для контраста с Temporal).
- [examples/event_sourcing_minimal.py](examples/event_sourcing_minimal.py) — мини-account: event log + fold вместо CRUD-таблицы.

---

## 1. Природа сбоев в распределённых системах

### 1.1 Восемь заблуждений распределённых вычислений

Сформулированные Джеймсом Гослингом и Питером Дойчем в Sun Microsystems, эти восемь заблуждений описывают допущения, которые регулярно приводят к багам в production:

| # | Заблуждение | Реальность |
|---|-------------|------------|
| 1 | Сеть надёжна | Пакеты теряются, соединения разрываются |
| 2 | Латентность нулевая | TCP-handshake, DNS, TLS — десятки мс |
| 3 | Полоса бесконечна | Bandwidth ограничивает throughput |
| 4 | Сеть безопасна | Атаки на уровне сети — норма |
| 5 | Топология стабильна | Rolling deploy меняет адреса |
| 6 | Один администратор | Множество команд, разные политики |
| 7 | Транспорт бесплатен | Маршалинг, сериализация, egress |
| 8 | Сеть однородна | Разные dc/cloud/edge → разная надёжность |

Temporal не отменяет эти заблуждения — он даёт инструмент моделировать процесс так, чтобы они не превращались в потерянные данные.

### 1.2 Виды сбоев, с которыми придётся жить

```
┌──────────────────────────────────────────┐
│ Crash failure       Процесс упал          │
│ Omission failure    Сообщение потерялось  │
│ Timing failure      Дедлайн не уложен     │
│ Byzantine failure   Узел врёт намеренно   │
│ Partition           DC изолирован от сети │
└──────────────────────────────────────────┘
```

Особое внимание в practice уделяют **partial failure**: одна операция в цепочке упала, остальные прошли, и теперь система в неконсистентном состоянии (списали деньги, но не выдали билет). Большая часть Temporal-API заточена под борьбу с этим явлением.

### 1.3 Теоремы CAP и PACELC

- **CAP** (Brewer): при сетевом разрыве (Partition) приходится выбирать между Consistency и Availability.
- **PACELC** (Abadi): даже без Partition приходится выбирать между Latency и Consistency.

Temporal Server сам по себе — CP-система (Cassandra/PostgreSQL/MySQL под капотом, кворум на запись), но **ваш workflow** через activities обращается к внешним системам с разными CAP-профилями. Поэтому activity должна быть готова к противоречивым ответам и таймаутам.

### 1.4 Как можно ошибиться без Temporal

Канонический пример — обработка платежа из обычного web-handler:

```python
# КАК НЕ НАДО
@app.post("/orders")
async def create_order(req: OrderRequest) -> OrderResponse:
    order_id = await db.insert_order(req)        # шаг 1
    payment = await stripe.charge(req.card)       # шаг 2
    await db.update_order(order_id, paid=True)    # шаг 3
    await email.send(req.email, "Receipt")        # шаг 4
    return OrderResponse(order_id=order_id)
```

Что может пойти не так:
- Между 2 и 3 упал процесс → деньги списаны, заказ висит как «не оплачен».
- Шаг 4 бросил исключение → клиент получит 500, заказ оплачен, письма нет.
- Stripe вернул timeout → не понятно, прошёл платёж или нет.
- Retry со стороны клиента → дублирующее списание.

Каждый из этих случаев требует своего «костыля»: outbox-таблиц, идемпотентных ключей, ручного reconciliation. Temporal закрывает большую часть проблем декларативно.

---

## 2. Идемпотентность, exactly-once и event sourcing

### 2.1 Идемпотентность

**Операция идемпотентна, если её повторное выполнение даёт тот же результат.**

```python
# Идемпотентно — UPSERT с естественным ключом
INSERT INTO orders (id, amount) VALUES ($1, $2)
ON CONFLICT (id) DO NOTHING

# Не идемпотентно — INSERT генерирует новую запись каждый вызов
INSERT INTO orders (amount) VALUES ($1) RETURNING id

# Идемпотентно через ключ — Stripe идемпотентный ключ
stripe.Charge.create(
    amount=1000, currency='usd',
    idempotency_key=f'order-{order_id}'  # повторные запросы вернут тот же charge
)
```

Правило: **любая activity, которая может ретраиться, должна быть идемпотентной**. Temporal сам не делает запросы идемпотентными — он только гарантирует at-least-once вызов.

→ См. рабочий пример [examples/idempotency_demo.py](examples/idempotency_demo.py).

### 2.2 At-least-once vs exactly-once

В строгом смысле в распределённых системах **exactly-once delivery невозможен** (см. Two Generals Problem). Но **exactly-once effect** достижим через комбинацию:

```
At-least-once delivery + Idempotent processing = Exactly-once effect
```

Temporal продаёт именно это: workflow логически выполнится «один раз», даже если worker падал и activity вызывалась трижды.

### 2.3 Event sourcing — теоретическая основа Temporal

Идея event sourcing: **вместо хранения текущего состояния, хранить лог событий, приведших к нему**.

```
Обычная БД:           Event sourcing:
+---+-------+         events:
|id | bal   |         { type: deposit, amt: 100 }
|1  | 75    |   ←     { type: deposit, amt: 50 }
+---+-------+         { type: withdraw, amt: 75 }

current state = fold(events, 0, apply)
```

Temporal хранит **Workflow Event History** — лог всех событий: запуск, завершение activity, signal, timer и т.д. При перезапуске workflow прокручивается по истории (replay) и приходит в то же состояние.

→ См. рабочий пример [examples/event_sourcing_minimal.py](examples/event_sourcing_minimal.py).

### 2.4 Saga pattern

В отсутствие 2PC (двухфазного коммита) для микросервисов используют **Saga** — цепочку локальных транзакций, каждая из которых имеет компенсирующее действие.

```
T1 (book_flight) → T2 (book_hotel) → T3 (charge_card)
                                          ↓ ошибка
              C2 (cancel_hotel) ← C1 (cancel_flight)
```

Два варианта реализации:
- **Choreography** — каждый сервис подписан на события и решает сам.
- **Orchestration** — центральный координатор управляет порядком.

Temporal — это orchestrator: код workflow явно описывает порядок и компенсации. Подробнее в [Части VI](../part6_advanced/README.md).

→ См. рабочий пример [examples/saga_choreography_vs_orchestration.py](examples/saga_choreography_vs_orchestration.py).

### 2.5 CQRS

**Command Query Responsibility Segregation** — разделение модели чтения и записи. В Temporal это отражено напрямую:
- **Signal** — command (изменяет состояние workflow);
- **Query** — query (читает состояние, не меняет историю).

---

**→ Дальше:** [Часть II — Знакомство с Temporal](../part2_temporal_intro/README.md)
