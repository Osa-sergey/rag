# Temporal для Python: учебник по durable execution и паттернам надёжности

> Полный курс по платформе Temporal и её Python SDK (`temporalio`). Материал разбит на семь частей по подпапкам, в каждой — лекция в `README.md` и практические примеры в `examples/`. Каждая часть запускается независимо.

---

## Содержание

| # | Часть | Папка | Главы |
|---|-------|-------|-------|
| I | Лекции — почему распределённые системы ломаются | [part1_distributed_systems/](part1_distributed_systems/README.md) | 1–2 |
| II | Знакомство с Temporal | [part2_temporal_intro/](part2_temporal_intro/README.md) | 3–4 |
| III | Workflows & Activities | [part3_workflows_activities/](part3_workflows_activities/README.md) | 5–7 |
| IV | Паттерны надёжности (retry, timeout, circuit breaker, bulkhead, graceful degradation) | [part4_reliability_patterns/](part4_reliability_patterns/README.md) | 8 |
| V | Интерактивность и время (Signals, Queries, Timers, Schedules) | [part5_interactivity_time/](part5_interactivity_time/README.md) | 9–10 |
| VI | Продвинутые темы (Versioning, Saga, Child workflows) | [part6_advanced/](part6_advanced/README.md) | 11–12 |
| VII | Production (Observability, Performance, FastAPI/Kafka/k8s) | [part7_production/](part7_production/README.md) | 13–15 |

**Базовые примеры** (используются всеми частями)

| Пример | Тема |
|--------|------|
| [ex01_workflows_basics/](ex01_workflows_basics/) | Workflows & Activities |
| [ex02_activity_patterns/](ex02_activity_patterns/) | Heartbeat, retry, cancellation |
| [ex03_signals_queries/](ex03_signals_queries/) | Signals, Queries, wait_condition |
| [ex04_child_workflows/](ex04_child_workflows/) | Child workflows, continue-as-new |
| [ex05_saga_compensation/](ex05_saga_compensation/) | Saga со стеком компенсаций |
| [ex06_timers_schedules/](ex06_timers_schedules/) | Durable timers, subscription lifecycle |

---

## Быстрый старт

```bash
pip install temporalio pytest pytest-asyncio

# Все базовые тесты (in-memory, без внешнего Temporal)
python -m pytest temporal_guide/tests/ -v

# Тесты дополнительных примеров каждой части
python -m pytest temporal_guide/part3_workflows_activities/examples/ -v
python -m pytest temporal_guide/part4_reliability_patterns/examples/ -v
python -m pytest temporal_guide/part5_interactivity_time/examples/ -v
python -m pytest temporal_guide/part6_advanced/examples/ -v
```

Часть II (`hello-workflow`) и часть VII (FastAPI/Prometheus/Kafka) рассчитаны на запуск против живого Temporal-сервера:

```bash
temporal server start-dev
```

---

## Маршруты обучения

### Минимальный (1–2 часа)
1. [Часть I → §1.4 «Как можно ошибиться без Temporal»](part1_distributed_systems/README.md#14-как-можно-ошибиться-без-temporal)
2. [Часть II → hello-workflow](part2_temporal_intro/README.md#43-hello-temporal--четыре-файла)
3. [Часть IV → §8.1 Retry](part4_reliability_patterns/README.md#81-retry)

### «Я уже что-то знаю про распределённые системы» (полдня)
1. Пробежать [Часть I](part1_distributed_systems/README.md), сосредоточиться на [§2 — идемпотентность, event sourcing, saga](part1_distributed_systems/README.md#2-идемпотентность-exactly-once-и-event-sourcing).
2. [Часть III целиком](part3_workflows_activities/README.md): детерминизм + параллелизм.
3. [Часть IV целиком](part4_reliability_patterns/README.md): пять паттернов resilience с примерами.
4. [ex05_saga_compensation/](ex05_saga_compensation/) для закрепления.

### Production-roll-out (день-два)
1. [Часть IV §8.4 Bulkhead](part4_reliability_patterns/README.md#84-bulkhead) — спроектировать task queue.
2. [Часть VI §11 Versioning](part6_advanced/README.md#11-versioning-и-безопасные-миграции) + [Replayer в CI](part6_advanced/examples/replayer_check.py).
3. [Часть VII §15 Интеграция и деплой](part7_production/README.md#15-интеграция-и-деплой) — FastAPI/Kafka/k8s.
4. Чек-лист: [Production checklist](part7_production/README.md#production-checklist).

---

## Глоссарий

| Термин | Значение |
|--------|----------|
| **Workflow** | Durable function, описывающая бизнес-процесс. |
| **Workflow Execution** | Конкретный «запуск» workflow (с уникальным `WorkflowID` + `RunID`). |
| **Activity** | Единица работы с side-effects (I/O, API, БД). |
| **Worker** | Процесс, исполняющий workflow и activity, поллящий task queue. |
| **Task Queue** | Логическая очередь, через которую worker получает задачи. |
| **Event History** | Лог всех событий workflow execution. |
| **Determinism** | Свойство workflow выдавать одинаковый результат при replay. |
| **Replay** | Воспроизведение workflow по event history. |
| **Signal** | Асинхронная команда в running workflow. |
| **Query** | Read-only обращение к workflow. |
| **Update** | Атомарное обращение, сочетающее запись и чтение. |
| **Heartbeat** | Сигнал прогресса от long-running activity. |
| **Retry Policy** | Конфигурация повторных попыток. |
| **Saga** | Паттерн распределённой транзакции через компенсации. |
| **Child Workflow** | Вложенный workflow с собственной историей. |
| **Continue-as-New** | Перезапуск workflow с чистой историей. |
| **Schedule** | Декларативное описание периодического запуска workflow. |
| **Sticky Cache** | Кеш workflow на worker'е для быстрого продолжения. |
| **Bulkhead** | Изоляция ресурсов между классами операций. |
| **Circuit Breaker** | Автомат защиты от каскадного отказа downstream. |
| **Graceful Degradation** | Урезанная работа системы при сбое зависимостей. |

---

## Источники

**Официальная документация**
- Temporal Documentation — https://docs.temporal.io/
- Python SDK — https://github.com/temporalio/sdk-python
- Python Samples — https://github.com/temporalio/samples-python
- Helm Charts — https://github.com/temporalio/helm-charts

**Distributed systems и паттерны**
- Saga Pattern — https://microservices.io/patterns/data/saga.html
- Release It! (Michael Nygard) — каноничная книга про circuit breaker, bulkhead, timeout.
- Designing Data-Intensive Applications (Martin Kleppmann) — главы про event sourcing, CAP/PACELC.

**Связанные гайды в этом репозитории**
- [killbill_guide/](../killbill_guide/) — биллинг как пример долгоживущих процессов.
