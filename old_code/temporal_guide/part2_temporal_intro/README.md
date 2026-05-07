# Часть II. Знакомство с Temporal

> Архитектура сервера, путь сообщения от клиента до worker'а, минимальный hello-workflow на Python SDK.

**Содержание**
3. [Архитектура Temporal](#3-архитектура-temporal)
4. [Установка и hello-workflow](#4-установка-и-hello-workflow)

**Дополнительные примеры в этой папке**
- [examples/hello/activities.py](examples/hello/activities.py) — single-activity «Hello, World» (запуск против реального сервера).
- [examples/hello/workflows.py](examples/hello/workflows.py) — workflow-обёртка.
- [examples/hello/worker.py](examples/hello/worker.py) — worker entry-point.
- [examples/hello/starter.py](examples/hello/starter.py) — клиент, стартующий workflow.
- [examples/hello/test_hello.py](examples/hello/test_hello.py) — тот же сценарий через `WorkflowEnvironment.start_local()` (без внешнего сервера).

---

## 3. Архитектура Temporal

### 3.1 Ключевая ментальная модель

> Temporal — это не библиотека. Temporal — это **база данных для выполнения кода**.

Аналогия: SQL-база гарантирует durable storage данных; Temporal Server гарантирует durable execution процессов. Вы описываете процесс декларативным кодом, Temporal Server обеспечивает, что он будет выполнен — даже если упадут worker, сеть, БД, а сам процесс длится месяц.

### 3.2 Компоненты

```
┌────────────────────────────────────────────────────────┐
│                   Ваше приложение                      │
│   FastAPI / Django / CLI / Cron job / Kafka consumer   │
└──────────────┬───────────────────────────┬─────────────┘
       start_workflow / signal      polls task queue
               │                           │
               ▼                           ▼
┌─────────────────────────┐  ┌─────────────────────────┐
│   Temporal Server       │  │      Worker Process     │
│ ┌─────────────────────┐ │  │ ┌─────────────────────┐ │
│ │ Frontend Service    │ │  │ │ Workflow Worker     │ │
│ │ History Service     │ │  │ │ Activity Worker     │ │
│ │ Matching Service    │ │  │ │ Your code           │ │
│ │ Worker Service      │ │  │ │  - workflows        │ │
│ └─────────────────────┘ │  │ │  - activities       │ │
│ ┌─────────────────────┐ │  │ └─────────────────────┘ │
│ │ Persistence (DB)    │ │  └─────────────────────────┘
│ │  Cassandra/PG/MySQL │ │
│ └─────────────────────┘ │
└─────────────────────────┘
```

- **Frontend** — gRPC API: точка входа клиентов и workers.
- **History** — пишет event history, обеспечивает durability.
- **Matching** — диспетчеризует tasks по очередям.
- **Worker Service** — внутренние системные таски (timers, retries).
- **Persistence** — Cassandra (рекомендована для масштаба) / PostgreSQL / MySQL.

### 3.3 Worker — где живёт ваш код

Worker — это ваш процесс на Python (или Go, Java, TypeScript), который:
1. Регистрирует workflows и activities.
2. Поллит **Task Queue** в сервере.
3. Получает Workflow Task / Activity Task.
4. Выполняет код, отдаёт результат серверу.

Worker stateless: его можно убить и перезапустить, durability обеспечивает Temporal Server.

### 3.4 Task Queue

Логическая очередь, по имени которой workers находят свои задачи. Один сервер может обслуживать десятки/сотни task queue, на каждой свой набор workers — это даёт изоляцию и шейдинг (см. [Часть VII](../part7_production/README.md)).

### 3.5 Жизненный цикл workflow execution

```
[client]                [server]                 [worker]
   │ start_workflow         │                       │
   │──────────────────────► │ persist WORKFLOW_STARTED
   │                        │ ─── WorkflowTask ───► │
   │                        │                       │ run code → schedule activity
   │                        │ ◄── command ──────────│
   │                        │ persist ACTIVITY_SCHEDULED
   │                        │ ─── ActivityTask ───► │ (тот же или другой worker)
   │                        │ ◄── result ───────────│ activity finished
   │                        │ persist ACTIVITY_COMPLETED
   │                        │ ─── WorkflowTask ───► │ continue workflow
   │                        │ ...                   │
   │                        │ persist WORKFLOW_COMPLETED
```

Каждое значимое событие записывается в Event History. При падении worker очередной task будет переотправлен, workflow проиграет историю и продолжит с места останова.

---

## 4. Установка и hello-workflow

### 4.1 Поднимаем Temporal Server

Самый простой способ — использовать Temporal CLI с in-memory dev server:

```bash
# Установка Temporal CLI (macOS / Linux / WSL)
curl -sSf https://temporal.download/cli.sh | sh

# Запуск dev server (UI на http://localhost:8233)
temporal server start-dev
```

Альтернативно — Docker Compose из официальной репы [temporalio/docker-compose](https://github.com/temporalio/docker-compose):

```bash
git clone https://github.com/temporalio/docker-compose.git
cd docker-compose
docker compose up -d
# UI: http://localhost:8080
```

### 4.2 Установка Python SDK

```bash
pip install temporalio
```

Минимальные требования: Python 3.9+. Под капотом — Rust core (тот же, что у других SDK), что даёт нативную производительность.

### 4.3 Hello, Temporal — четыре файла

Все четыре файла лежат в [examples/hello/](examples/hello/):

```
examples/hello/
├── activities.py   # @activity.defn say_hello
├── workflows.py    # @workflow.defn GreetingWorkflow
├── worker.py       # запускает worker против localhost:7233
└── starter.py      # стартует workflow и печатает результат
```

Запуск (нужен живой `temporal server start-dev`):

```bash
# Терминал 1
python -m temporal_guide.part2_temporal_intro.examples.hello.worker

# Терминал 2
python -m temporal_guide.part2_temporal_intro.examples.hello.starter
```

### 4.4 Что произошло под капотом

1. `starter.py` отправил серверу запрос `StartWorkflowExecution`.
2. Сервер записал `WORKFLOW_EXECUTION_STARTED` в event history.
3. Сервер положил workflow task в очередь `hello-task-queue`.
4. `worker.py` забрал task, исполнил `GreetingWorkflow.run`, столкнулся с `execute_activity` → отправил серверу команду `ScheduleActivityTask`.
5. Сервер положил activity task в ту же очередь, тот же worker (или другой) подобрал, выполнил `say_hello`.
6. Результат пробрасывается в workflow, который продолжает выполнение и завершается.

Если на любом шаге убить worker и перезапустить — всё доедет.

### 4.5 Тестирование без сервера

Temporal Python SDK поставляется с `WorkflowEnvironment`, который поднимает локальный test-server. Готовый тест: [examples/hello/test_hello.py](examples/hello/test_hello.py).

```bash
python -m pytest temporal_guide/part2_temporal_intro/examples/hello/test_hello.py -v
```

В каталоге [tests/](../tests/) все примеры используют этот подход.

---

**← Назад:** [Часть I — Лекции](../part1_distributed_systems/README.md) | **→ Дальше:** [Часть III — Workflows & Activities](../part3_workflows_activities/README.md)
