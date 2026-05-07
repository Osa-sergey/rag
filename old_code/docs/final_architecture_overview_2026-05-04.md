# Итоговый обзор архитектуры Nothy / Habr

Дата: 2026-05-04  
Архитектурный контекст: `D:\vault\project_live\PARA\projects\nothy` + `D:\repo\airflow\habr`  
Назначение документа: зафиксировать рассуждения, итоговые выводы и рекомендуемую общую архитектуру проекта.

## 1. Короткий итог

Проект стоит развивать не как отдельный RAG-пайплайн, а как **платформу персонального AI-ассистента и оркестратора действий**.

Основная идея:

- система собирает персональные данные из разных источников;
- нормализует их в общий формат;
- строит базу знаний в vector store и graph store;
- позволяет визуально собирать пайплайны обработки;
- публикует пайплайны как tools для LLM-агента;
- поддерживает долгоживущие задачи через Temporal;
- исполняет data/ML DAG через Dagster и `dagster_dsl`;
- связывает события через Kafka;
- работает с несколькими чатами одновременно;
- защищает данные и действия через ACL, Keycloak, policy layer, dry-run и approvals;
- в дальнейшем подключается к умному дому, календарю и домашнему помощнику.

Главный архитектурный вывод: **ядром системы должен стать не RAG сам по себе, а управляемая, безопасная и расширяемая платформа исполнения пользовательских и автоматических пайплайнов вокруг персонального знания**.

## 2. Роль репозиториев

### 2.1 `nothy`

`D:\vault\project_live\PARA\projects\nothy` стоит считать продуктово-архитектурным vault.

Его роль:

- хранить требования;
- фиксировать доменную модель;
- вести roadmap;
- хранить ADR;
- систематизировать пользовательские сценарии;
- описывать интеграции с умным домом, календарём, ассистентом;
- хранить приватные размышления и проектные решения.

`nothy` отвечает на вопрос: **что строим и зачем**.

Важные продуктовые требования из `nothy/nrag`:

- управление правами и приватностью;
- автоматизированные решения в умном доме;
- планирование времени под цели;
- единый интерфейс взаимодействия: chat, voice, API;
- объяснимые рекомендации;
- плагинная архитектура;
- аудит и traceability;
- право на удаление данных;
- локальный режим;
- метрики качества и мониторинг;
- подключение разных источников данных;
- graph + vector knowledge base;
- гибридный retrieval;
- self-learning и адаптация.

### 2.2 `habr`

`D:\repo\airflow\habr` стоит считать основной implementation-базой.

Его текущая роль:

- Python-монорепозиторий с RAG/knowledge ядром;
- место, где уже реализуются pipeline DSL, tools, ACL, UI, Temporal/Kafka/Dagster patterns;
- экспериментальная база для будущего `AI Agent Orchestrator`.

`habr` отвечает на вопрос: **как строим это в коде**.

При конфликте:

- продуктовая рамка берётся из `nothy`;
- более новое техническое видение берётся из `habr`;
- итоговые архитектурные решения фиксируются обратно в `nothy/docs`.

## 3. Текущее состояние `habr`

### 3.1 Уже сильные части

В репозитории уже есть несколько зрелых или почти зрелых блоков:

- `document_parser` - парсинг HTML/Markdown/CSV в структурированный YAML.
- `raptor_pipeline` - RAPTOR, chunking, summaries, embeddings, Neo4j/Qdrant.
- `retrieval` - гибридный поиск.
- `stores` - Neo4j и Qdrant abstractions.
- `vault_parser` - работа с Obsidian vault.
- `vault_acl` - RBAC, glob policies, inline ACL, grants.
- `vault_acl/keycloak_adapter.py` - начат Keycloak/OIDC bridge.
- `dagster_dsl` - YAML/Python pipeline DSL, StepRegistry, Pydantic schemas, callbacks, output refs.
- `rag_tools` - MCP и LangGraph tools над модулями.
- `ui` - React/pnpm, DAG Builder, Knowledge UI, ui-kit, Storybook.
- `voice_bot` - Telegram/voice interface with integrations.
- `temporal_examples`, `temporal_guide` - durable execution patterns.
- `kafka_streams_examples` - stream processing patterns.
- `dagster_examples` - Dagster reference patterns.

Вывод: проект уже прошёл стадию "идея без кода". Самая важная работа теперь - **связать существующие модули в устойчивую архитектурную вертикаль**.

### 3.2 Главные пробелы

Сейчас не хватает:

- живого `UI -> dagster_dsl` bridge;
- production backend для DAG Builder;
- production Temporal workflow для пайпов;
- реального Kafka bridge между событиями, пайпами, UI и агентом;
- Tool Registry для pipeline-as-tool;
- общего policy/autonomy слоя;
- multi-dialog agent runtime;
- единого event contract;
- artifact store для больших outputs, diffs, traces;
- eval/quality слоя для RAG;
- safe action gateway для умного дома и календаря;
- инфраструктурного профиля для Temporal, Kafka, Keycloak, Dagster webserver.

## 4. Архитектурное рассуждение

### 4.1 Почему это не просто RAG

Изначальная идея nrag - база знаний о пользователе для персонализированных решений. Но требования быстро выходят за границы обычного RAG:

- есть долгие задачи;
- есть автоматические события;
- есть действия во внешнем мире;
- есть разные интерфейсы: chat, voice, API, UI;
- есть приватность и ACL;
- есть необходимость объяснять решения;
- есть self-learning;
- есть smart-home сценарии.

Обычный RAG отвечает на вопрос "что найти и как ответить". Здесь система должна отвечать ещё и на вопросы:

- можно ли это действие выполнять;
- нужно ли подтверждение;
- как отследить процесс;
- как вернуть результат в нужный чат;
- как сохранить trace;
- как откатить или компенсировать действие;
- как встроить новый источник или новый action adapter.

Поэтому правильнее мыслить систему как **AI Orchestrator вокруг персонального знания**.

### 4.2 Почему нужен Temporal

Temporal нужен не для обычного поиска и не для каждого маленького шага. Он нужен там, где процесс живёт во времени:

- пользователь запустил долгую обработку;
- процесс ждёт approve/reject;
- нужно отменить задачу;
- нужно восстановиться после падения worker;
- нужно выполнить retry;
- нужно сохранить статус;
- нужно вернуть callback в чат;
- нужно выполнить compensation.

Пример: "обнови граф знаний, но перед записью новых связей покажи мне diff". Это не просто pipeline execution. Это workflow с состоянием, ожиданием решения и потенциальным откатом.

### 4.3 Почему нужен Dagster

Dagster нужен для data/ML orchestration:

- assets;
- data DAG;
- schedules;
- partitions;
- materialization metadata;
- asset checks;
- reproducible processing.

Он хорошо подходит для цепочек:

```text
parse -> chunk -> summarize -> embed -> update graph -> build concepts -> reindex retrieval
```

Dagster не должен становиться "чатовой state machine", а Temporal не должен заменять data orchestration. Их нужно использовать вместе.

### 4.4 Почему нужен Kafka

Kafka нужен как event backbone:

- новые статьи;
- изменения файлов;
- завершение пайпа;
- запрос approval;
- решение approval;
- feedback пользователя;
- события умного дома;
- календарные изменения;
- callbacks агенту.

Kafka не должен хранить сложную бизнес-логику. Он передаёт события. Состояние долгих процессов держит Temporal.

### 4.5 Почему нужен policy layer

LLM-агент, UI, Kafka-trigger и API не должны иметь разные правила доступа. Если каждый слой начнёт проверять права по-своему, система быстро станет опасной.

Нужен единый policy layer, который проверяет:

- пользователя;
- tenant;
- роли;
- права на данные;
- тип действия;
- уровень автономности;
- нужен ли dry-run;
- нужен ли approval;
- можно ли выполнить действие автоматически;
- надо ли писать audit.

Особенно важно для умного дома: агент не должен напрямую управлять реальными устройствами. Только через safe action gateway.

## 5. Рекомендуемая целевая архитектура

```mermaid
flowchart TD
    Channels["Web UI / Telegram / Voice / API / Smart Home"] --> Agent["Agent Runtime"]
    Agent --> Memory["User Memory / Context"]
    Agent --> Policy["Policy Layer"]
    Policy --> ToolRegistry["Tool Registry"]
    ToolRegistry --> Temporal["Temporal Workflows"]
    Temporal --> Dagster["Dagster / dagster_dsl"]
    Dagster --> Modules["Domain Modules"]
    Modules --> Stores["Neo4j / Qdrant / Postgres / Redis / File Storage"]
    Temporal <--> Kafka["Kafka Event Bus"]
    Agent <--> Kafka
    UI["DAG Builder / Knowledge UI"] --> Backend["UI Backend"]
    Backend --> ToolRegistry
    Backend --> Dagster
    Backend --> Stores
    Keycloak["Keycloak / OIDC"] --> Policy
    ACL["vault_acl"] --> Policy
    ActionGateway["Safe Action Gateway"] --> External["Calendar / Smart Home / Notifications"]
    Policy --> ActionGateway
```

### 5.1 Слои системы

1. **Channels**
   - Web UI;
   - Telegram;
   - Voice;
   - API;
   - future smart-home events.

2. **Agent Runtime**
   - multi-dialog sessions;
   - tool calling;
   - quick tools vs long workflows;
   - routing callbacks into correct dialog;
   - user context loading.

3. **Memory / Context**
   - user preferences;
   - current projects;
   - recent interactions;
   - pending workflows;
   - feedback signals.

4. **Policy Layer**
   - ACL;
   - Keycloak/OIDC principal;
   - autonomy levels;
   - allowlist;
   - dry-run;
   - approval;
   - audit.

5. **Tool Registry**
   - static tools from `rag_tools`;
   - dynamic tools generated from pipeline YAML;
   - JSON Schema for tool parameters;
   - tool descriptions for LLM;
   - policy metadata.

6. **Temporal Workflows**
   - durable pipeline lifecycle;
   - approvals;
   - cancellation;
   - status queries;
   - compensation;
   - event publication.

7. **Dagster / dagster_dsl**
   - execution of data/ML graph;
   - validation;
   - dry-run;
   - schedules;
   - asset metadata.

8. **Domain Modules**
   - document parsing;
   - source connectors;
   - normalizers;
   - RAG processors;
   - graph builders;
   - retrieval;
   - self-learning processors.

9. **Stores**
   - Neo4j for graph;
   - Qdrant for vectors;
   - Postgres for app state;
   - Redis for cache;
   - file/object storage for artifacts.

10. **Safe Action Gateway**
    - calendar writes;
    - smart-home actions;
    - notifications;
    - file writes;
    - all external side effects.

## 6. Центральный контракт: Pipeline YAML

Существующий `dagster_dsl` уже даёт хорошую основу:

- pipeline name;
- global config;
- metadata;
- steps;
- dependencies;
- outputs;
- inputs;
- callbacks;
- Pydantic validation.

Его нужно расширить так, чтобы один YAML был понятен:

- UI;
- backend;
- Dagster DSL;
- Tool Registry;
- Temporal;
- Kafka trigger layer;
- policy layer;
- audit/observability.

Рекомендуемое расширение:

```yaml
name: knowledge_update

metadata:
  owner: data-team
  domain: knowledge

tool:
  enabled: true
  name: update_knowledge_graph
  description: "Обновляет граф знаний по источникам и возвращает diff."
  parameters:
    source_ids:
      type: array
      items:
        type: string
  estimated_duration: "5-30 min"

policy:
  mode: conservative
  allowlist:
    - read
    - fetch
    - analyze
  require_approval:
    - update_graph
    - delete
    - external_action
  dry_run: true

autonomy:
  level: 1
  auto_actions:
    - read
    - analyze
  notify_actions:
    - update_graph
  blocked_actions:
    - delete
    - payment

triggers:
  - type: kafka
    topic: articles.new
    filter:
      source: habr
    params:
      source_ids: "{{ event.article_ids }}"

runtime:
  engine: temporal
  task_queue: knowledge
  execution_timeout: "6h"
  idempotency_key: "{{ user_id }}:{{ pipeline.name }}:{{ event.id }}"

observability:
  trace: true
  persist_inputs: false
  persist_outputs: ref

steps:
  parse:
    module: document_parser.parse_csv
    config:
      input_file: data/habr_posts.csv
      output_dir: parsed_yaml
    outputs:
      output_dir: str

  raptor:
    module: raptor_pipeline.run
    depends_on:
      - parse
    inputs:
      input_dir: "${{ steps.parse.output_dir }}"
```

Критичное правило: новые секции должны быть optional. Старые pipeline YAML должны продолжить валидироваться без изменений.

## 7. Multi-dialog модель

Система должна поддерживать несколько одновременных чатов и задач.

Каждое действие должно иметь:

- `dialog_id`;
- `user_id`;
- `tenant_id`;
- `correlation_id`;
- `workflow_id`, если стартует долгий workflow;
- `pipeline_id`, если запущен pipeline.

Типовой поток:

```text
User: "Обнови граф знаний"
  -> Agent Runtime
  -> Policy check
  -> Tool Registry
  -> Temporal Workflow
  -> Dagster DSL run
  -> Kafka pipeline.status/result
  -> Agent callback
  -> ответ в тот же dialog_id
```

Пользователь не должен ждать долгую задачу синхронно. Агент должен отвечать:

```text
Запустил обработку. Я вернусь сюда с результатом, когда пайплайн завершится или понадобится подтверждение.
```

## 8. Модульное разбиение внутри implementation repo

Пока проект активно меняется, лучше не дробить ядро на много физических репозиториев. Вместо этого стоит держать `habr` как монорепозиторий, но жёстко выделить внутренние модули.

Рекомендуемые внутренние границы:

```text
contracts/
knowledge_core/
pipeline_engine/
durable_orchestrator/
event_bus/
tool_registry/
agent_runtime/
access_control/
ui_backend/
connectors/
action_gateway/
evals/
infra/
```

### 8.1 `contracts`

Содержит:

- Pydantic schemas;
- event contracts;
- trace models;
- plugin interfaces;
- common typed IDs;
- shared error models.

Правило: `contracts` не зависит от проектных реализаций. Остальные модули могут зависеть от `contracts`.

### 8.2 `knowledge_core`

Содержит:

- `document_parser`;
- `raptor_pipeline`;
- `retrieval`;
- `concept_builder`;
- `topic_modeler`;
- `stores`;
- graph/vector knowledge logic.

### 8.3 `pipeline_engine`

Содержит:

- `dagster_dsl`;
- pipeline validation;
- dry-run;
- Dagster runners;
- pipeline schema extensions.

### 8.4 `durable_orchestrator`

Содержит:

- Temporal workflows;
- Temporal activities;
- approval signals;
- status queries;
- cancellation;
- compensation.

### 8.5 `event_bus`

Содержит:

- Kafka topic definitions;
- producers;
- consumers;
- event schemas;
- idempotency utilities.

### 8.6 `tool_registry`

Содержит:

- static tool registration;
- dynamic pipeline-to-tool generation;
- JSON Schema export;
- MCP/LangGraph/OpenAI-compatible tool definitions;
- tool policy metadata.

### 8.7 `agent_runtime`

Содержит:

- multi-dialog state;
- memory/context loading;
- tool routing;
- callback routing;
- quick vs long-running decision;
- user-facing status messages.

### 8.8 `access_control`

Содержит:

- `vault_acl`;
- Keycloak/OIDC adapter;
- policy layer;
- autonomy checks;
- audit logging.

### 8.9 `ui_backend`

Содержит:

- API or GraphQL for DAG Builder;
- API for Knowledge UI;
- auth middleware;
- subscriptions/status streaming;
- pipeline validate/dry-run/run endpoints.

### 8.10 `connectors`

Содержит:

- Obsidian connector;
- calendar connector;
- YouTube connector;
- Habr connector;
- email/finance/home events later.

### 8.11 `action_gateway`

Содержит:

- calendar write adapter;
- smart-home action adapter;
- notification adapter;
- file write adapter;
- dry-run and approval wrappers;
- compensation hooks.

### 8.12 `evals`

Содержит:

- golden questions;
- retrieval metrics;
- hallucination checks;
- graph consistency checks;
- regression tests for RAG and agent behavior.

## 9. Физические репозитории

### 9.1 Сейчас

Не стоит прямо сейчас дробить implementation на много репозиториев.

Оставить:

- `nothy` - product and architecture vault;
- `habr` - implementation monorepo.

### 9.2 Позже

Когда появится стабильный первый вертикальный срез, можно выделять:

- `nothy-infra` - Docker Compose, Helm, Ansible, dev/prod deployment, observability;
- `nothy-ui` - если UI получит отдельный lifecycle;
- `nothy-plugins` - если появятся внешние плагины и сторонние connector/action adapters;
- `nothy-clients` - Telegram, voice, mobile, desktop, browser extension.

Главный критерий выделения репозитория: отдельный release lifecycle, отдельная команда или независимый runtime.

## 10. Преимущества рекомендуемой архитектуры

### 10.1 Масштабируемость по смыслу

Архитектура позволяет двигаться от текущего Habr/RAG кейса к персональному ассистенту и умному дому без смены ядра.

### 10.2 Расширяемость

Новые источники, processors и actions добавляются через plugin-like contracts, а не через переписывание ядра.

### 10.3 Безопасность

Опасные действия проходят через policy layer, autonomy levels, dry-run и Temporal approvals.

### 10.4 Наблюдаемость

Temporal даёт workflow history, Dagster даёт materialization metadata, policy layer даёт audit, retrieval даёт trace.

### 10.5 Multi-dialog UX

Пользователь может запускать долгие задачи и продолжать общение. Результаты возвращаются в нужный диалог.

### 10.6 Pipeline-as-tool

UI становится не просто панелью настроек, а способом расширять способности агента.

## 11. Риски и недостатки

### 11.1 Слишком много инфраструктуры

Temporal, Dagster, Kafka, Keycloak, UI, MCP, graph/vector stores и agent runtime вместе могут перегрузить разработку.

Решение: идти вертикальными срезами, а не строить все слои одновременно.

### 11.2 Pipeline YAML может стать слишком сложным

Если быстро добавить туда `tool`, `policy`, `runtime`, `triggers`, `observability`, есть риск получить тяжёлый манифест.

Решение:

- versioned schema;
- optional sections;
- strict validation;
- миграции схем;
- простые presets.

### 11.3 GraphQL Federation может быть преждевременной

Для первого backend достаточно FastAPI или одного GraphQL-сервиса.

Решение: начать с простого API, Federation оставить как future architecture, когда появятся независимые subgraphs.

### 11.4 Idempotency

Kafka events, Temporal retries и Dagster reruns могут создавать дубли.

Решение:

- idempotency keys;
- source hash;
- semantic dedup;
- event keys;
- exactly-once там, где нужно;
- compensation для actions.

### 11.5 RAG quality

Архитектура может быть хорошей, но ответы всё равно будут плохими без evals.

Решение: ввести `evals` как отдельный обязательный модуль.

### 11.6 Smart-home safety

Умный дом опасен, если LLM получает прямые actions.

Решение: только через `action_gateway`, dry-run, allowlist, approvals и conservative mode.

## 12. Первый вертикальный срез

Главная рекомендация: не начинать с полной платформы. Начать с одного end-to-end сценария.

Целевой поток:

```text
Pipeline YAML
  -> validate
  -> dry-run
  -> Temporal PipelineWorkflow
  -> dagster_dsl execution
  -> status query
  -> Kafka or in-memory callback event
  -> Agent/UI callback by dialog_id
  -> audit trace
```

### Definition of Done

Первый срез готов, если:

- можно получить список registered steps;
- можно написать или собрать pipeline YAML;
- YAML валидируется;
- dry-run показывает порядок выполнения;
- pipeline запускается как Temporal workflow;
- workflow запускает `dagster_dsl`;
- статус доступен через query/API;
- результат возвращается callback-событием;
- callback привязан к `dialog_id`;
- dangerous action требует approval;
- решения пишутся в audit/trace.

Этот срез докажет ключевую архитектурную гипотезу: **visual/typed pipeline -> durable execution -> callback into dialog -> policy and audit**.

## 13. Рекомендуемый порядок работ

### Этап 1. Зафиксировать contracts

- Ввести `contracts` или хотя бы папку/пакет с shared schemas.
- Описать базовые модели:
  - `PipelineRunRequest`;
  - `PipelineRunStatus`;
  - `PipelineResult`;
  - `ExecutionTrace`;
  - `PolicyDecision`;
  - `ApprovalRequest`;
  - `AgentCallbackEvent`.

### Этап 2. Расширить Pipeline YAML

- Добавить optional `tool`;
- добавить optional `policy`;
- добавить optional `autonomy`;
- добавить optional `runtime`;
- добавить optional `triggers`;
- добавить optional `observability`;
- сохранить совместимость старых YAML.

### Этап 3. Минимальный UI backend

Сделать endpoints:

- `GET /steps`;
- `GET /steps/{module}/schema`;
- `POST /pipeline/validate`;
- `POST /pipeline/dry-run`;
- `POST /pipeline/run`;
- `GET /pipeline/run/{id}/status`.

Для первого шага REST проще GraphQL Federation.

### Этап 4. Temporal PipelineWorkflow

Сделать:

- `PipelineWorkflow`;
- activity validate;
- activity run dagster_dsl;
- query status;
- signal cancel;
- signal approve/reject;
- publish callback.

### Этап 5. Tool Registry

Сделать:

- pipeline YAML -> tool definition;
- required `tool.description`;
- policy metadata;
- static tools from `rag_tools`;
- dynamic tools from saved pipelines.

### Этап 6. Policy Layer

Сделать:

- единый policy check для tool calls;
- подключение `vault_acl`;
- подключение `KeycloakGatekeeper`;
- dry-run;
- approval required;
- audit.

### Этап 7. Agent Runtime

Сделать:

- sessions by `dialog_id`;
- active workflows by dialog;
- quick tool calls;
- long-running workflows;
- callback consumer;
- memory/context.

### Этап 8. Kafka

Сначала можно обойтись in-memory callbacks. После первого среза добавить Kafka/Redpanda:

- `pipeline.trigger`;
- `pipeline.status`;
- `pipeline.result`;
- `approval.requested`;
- `approval.decided`;
- `agent.callback`;
- `user.feedback`.

### Этап 9. Smart Home and Calendar

Начинать только после policy layer:

1. read-only ingestion;
2. recommendations;
3. dry-run actions;
4. approval actions;
5. limited autonomous actions.

## 14. Итоговые ADR

### ADR-001. `nothy` и `habr` имеют разные роли

`nothy` - продуктовый и архитектурный vault.  
`habr` - implementation monorepo.

### ADR-002. Система строится как AI Agent Orchestrator

RAG является одним из модулей, а не всей системой.

### ADR-003. Temporal и Dagster используются вместе

Temporal - durable бизнес-процессы, approvals, long-running tasks.  
Dagster - data/ML DAG, assets, schedules, materialization metadata.

### ADR-004. Kafka используется как event backbone

Kafka передаёт события, но не хранит долгую бизнес-логику.

### ADR-005. Pipeline YAML становится центральным контрактом

Один YAML должен связывать UI, backend, Dagster DSL, Tool Registry, Temporal и policy.

### ADR-006. Agent не выполняет опасные действия напрямую

Все external actions идут через policy layer и action gateway.

### ADR-007. Keycloak хранит identity, `vault_acl` хранит resource policy

Не переносить glob/path rules в Keycloak. Keycloak отвечает за user, roles, tenant, MFA.

### ADR-008. Smart home actions идут только через safe action gateway

Любое действие с внешним миром требует declared side effect, dry-run, autonomy level, audit и при необходимости approval.

### ADR-009. Сначала монорепозиторий, потом физическое дробление

Пока архитектура быстро меняется, ядро лучше держать вместе.

### ADR-010. Quality/evals являются частью архитектуры

RAG без evals нельзя считать устойчивым компонентом платформы.

## 15. Уточнение по access control

`D:\repo\airflow\habr\authorization_system.md` задаёт правильную базовую модель доступа: Keycloak и `vault_acl` не конкурируют, а закрывают разные уровни.

Базовые слои:

- **Directory layer** - LDAP/FreeIPA/AD или встроенная база Keycloak. Источник истины о людях, группах и атрибутах.
- **Federation layer** - Keycloak realm `vault`: login, SSO, JWT, MFA, роли, tenant claim.
- **Policy layer** - `vault_acl`: конкретное решение `principal + path + action -> allow/deny`.
- **Telemetry layer** - audit и метрики решений авторизации.

Главный инвариант: **Keycloak не должен знать пути Obsidian vault, а `vault_acl` не должен знать, откуда пришла identity**. Keycloak хранит людей, роли, tenant и MFA. `vault_acl` хранит правила на ресурсы: glob policy, inline ACL во frontmatter и runtime grants.

### 15.1 Что уже есть

В `habr` уже реализованы важные части:

- `vault_acl.models.Permission` - битовые права `READ`, `WRITE`, `DELETE`, `CREATE`, `ALL`;
- `RuleResolver` - побитовое вычисление прав с приоритетами, specificity и deny-wins;
- `VaultGatekeeper` - удобный фасад `can_read`, `can_write`, `filter_readable`;
- inline ACL во frontmatter с приоритетом около `200`;
- `GrantStore` - запросы доступа, approve/deny/revoke, временные и постоянные гранты;
- `KeycloakIdentityProvider` - JWKS/JWT validation, роли, tenant, MFA;
- `AuthenticatedPrincipal` - единый объект пользователя для backend/tool/runtime;
- `TenantRouter` - выбор `VaultGatekeeper` по tenant;
- `KeycloakGatekeeper` - связка token -> principal -> tenant policy -> decision -> audit.

Это уже не просто набросок. Для файлового vault слой доступа концептуально собран.

### 15.2 Что нужно расширить для AI-системы

Текущая модель прав хорошо покрывает файлы, но будущая система шире Obsidian path ACL. Нужно поднять её до **Access Control Plane**.

Нужны ресурсы не только типа file:

- `vault_file`;
- `chunk`;
- `embedding`;
- `graph_node`;
- `graph_edge`;
- `summary`;
- `concept`;
- `pipeline`;
- `tool`;
- `workflow`;
- `chat_message`;
- `generated_artifact`;
- `external_object`: календарь, устройство умного дома, задача, уведомление.

Нужны действия не только `read/write/delete/create`:

- `process`;
- `embed`;
- `summarize`;
- `extract_entities`;
- `update_graph`;
- `use_for_decision`;
- `share_with_agent`;
- `export`;
- `trigger_external_action`;
- `approve`;
- `revoke`.

Текущий `Permission` можно оставить для файлового уровня, но поверх него нужен отдельный `ActionPolicy`/`PurposePolicy`, потому что "прочитать файл" и "использовать этот файл для автономного решения в умном доме" - разные разрешения.

### 15.3 Grants должны стать Temporal workflow

`GrantStore` сейчас in-memory и подходит как доменная модель. Для целевой системы grant/approval должен жить через Temporal:

```text
tool/pipeline/agent asks for resource
  -> Access Control Plane checks policy
  -> if denied but requestable, creates AccessRequest
  -> Temporal waits for owner approve/reject signal
  -> approved request creates AccessGrant with TTL and scope
  -> original workflow resumes
  -> audit event is written
```

Минимальная модель запроса:

```text
AccessRequest
  id
  requester_principal
  owner_principal
  resource_ref
  requested_actions
  purpose
  duration
  derived_outputs_policy
  reason
  workflow_id
  dialog_id
```

Это хорошо стыкуется с мультидиалоговой системой: если пайплайну нужен доступ к чужому объекту, пользователь не теряет контекст, а получает callback в нужный чат.

### 15.4 Главное место риска: производные данные

Самая опасная утечка будет не через исходный Markdown-файл, а через производные артефакты:

- chunks;
- embeddings;
- summaries;
- RAPTOR tree nodes;
- graph nodes/edges;
- extracted concepts;
- cached agent answers;
- tool outputs.

Правило: **любой производный артефакт должен наследовать ACL, provenance и owner/source refs от исходников**. Если summary собрана из трёх файлов с разными правами, её видимость должна быть не шире самого строгого источника или должна храниться как composition с per-source фильтрацией.

Permission-aware retrieval должен фильтровать кандидатов до генерации ответа, а не после. Иначе LLM уже увидит запрещённый контекст.

### 15.5 Инкрементальное обновление с правами

Граф знаний поверх Obsidian vault должен обновляться инкрементально:

```text
file changed
  -> hash/block hash check
  -> parse changed blocks only
  -> update chunks
  -> recompute embeddings for changed chunks
  -> update affected graph nodes/edges
  -> mark derived summaries/concepts stale
  -> create graph update diff
  -> policy/approval check
  -> apply or reject
```

Каждый шаг должен сохранять lineage:

```text
derived_artifact_id
source_refs
source_hashes
created_by: human | agent | system
created_by_workflow_id
tenant_id
acl_labels
review_status: draft | reviewed | approved | rejected
```

Так граф знаний становится "мозгом" системы без нарушения видимости: агент может принимать решения только на основании тех узлов и источников, которые разрешены текущему principal и purpose.

### 15.6 Практические выводы

Для дальнейшей архитектуры нужно добавить отдельный модуль `access_control` или `policy_plane`, который объединяет:

- Keycloak/OIDC principal;
- `vault_acl` для файловых path rules;
- grants/approval workflows;
- purpose/action policy;
- ACL inheritance для derived artifacts;
- audit and trace;
- policy checks для tools, pipelines, agent runtime и action gateway.

Первый реалистичный шаг: подключить `AuthenticatedPrincipal` и `PolicyDecision` к запуску pipeline/tool, а затем сделать Temporal workflow для `AccessRequest`. После этого можно безопасно развивать граф знаний, dynamic tools и интеграции с умным домом.

## 16. Финальный вывод

Рекомендуемая архитектура для проекта:

```text
Product Vault: nothy
Implementation Monorepo: habr

Channels
  -> Agent Runtime
  -> Policy Layer
  -> Tool Registry
  -> Temporal Workflows
  -> Dagster / dagster_dsl
  -> Knowledge and Action Modules
  -> Stores and External Systems

Kafka connects events.
Keycloak and vault_acl protect identity and resources.
Pipeline YAML is the central contract.
Action Gateway protects calendar and smart-home actions.
Evals protect quality.
```

Самый важный следующий шаг: **собрать первый вертикальный срез `Pipeline YAML -> validate/dry-run -> Temporal workflow -> dagster_dsl run -> status/callback -> policy/audit`**.

После этого архитектура перестанет быть только схемой и станет рабочим каркасом, вокруг которого можно планомерно развивать UI, агентность, Kafka-интеграции, self-learning, календарь и умный дом.
