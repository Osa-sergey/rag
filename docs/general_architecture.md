# Общая архитектура Nothy

Дата фиксации: 2026-05-04  
Контекст: `D:\vault\project_live\PARA\projects\nothy` и `D:\repo\airflow\habr`  
Статус: целевая архитектурная рамка для дальнейшей разработки

## 1. Короткая формула системы

Nothy стоит развивать как **платформу персонального AI-ассистента и оркестратора действий вокруг защищенного графа знаний**.

Система должна:

- собирать данные из разных источников;
- инкрементально обновлять Obsidian-based knowledge graph;
- строить vector/graph/RAPTOR представления;
- позволять собирать пайплайны обработки через графический UI;
- превращать пайплайны и отдельные модули в tools для LLM;
- поддерживать несколько диалогов и долгоживущие задачи;
- запрашивать разрешения у владельцев объектов;
- защищать исходные и производные данные через Keycloak, `vault_acl`, grants и policy layer;
- интегрироваться с календарем, умным домом, голосовым интерфейсом и внешними сервисами;
- сохранять trace, audit, lineage и возможность объяснить, почему было принято решение.

Главный вывод: это не просто RAG и не просто набор Dagster jobs. Это **AI Agent Orchestrator**, где RAG, RAPTOR, Dagster, Temporal, UI, MCP, smart home и access control являются слоями одной системы.

## 2. Роли текущих репозиториев

### `nothy`

`D:\vault\project_live\PARA\projects\nothy` - продуктово-архитектурный vault.

Его роль:

- фиксировать требования;
- хранить системные обзоры;
- вести roadmap;
- описывать ADR;
- собирать пользовательские сценарии;
- хранить проектные выводы по nrag, ncalendar, умному дому и ассистенту.

`nothy` отвечает на вопрос: **что строим и зачем**.

### `habr`

`D:\repo\airflow\habr` - implementation-база.

Его роль:

- хранить код RAPTOR/RAG/knowledge pipeline;
- развивать `dagster_dsl`;
- хранить UI DAG Builder и Knowledge UI;
- развивать `vault_acl`, Keycloak bridge и policy integration;
- хранить Temporal, Kafka, MCP, LangGraph, voice bot и orchestration examples;
- служить текущим техническим полигоном для общей платформы.

`habr` отвечает на вопрос: **как строим это в коде**.

Пока архитектура активно меняется, implementation лучше держать как монорепозиторий. Физическое дробление стоит делать только после первого устойчивого вертикального среза.

## 3. Текущее состояние

В `habr` уже есть важная основа:

- `raptor_pipeline` - RAPTOR pipeline, chunking, summaries, embeddings, Neo4j/Qdrant;
- `document_parser` и `vault_parser` - парсинг документов и Obsidian vault;
- `retrieval` и `stores` - поиск, graph/vector storage;
- `dagster_dsl` - YAML/Python DSL для сборки pipeline из шагов;
- `ui/apps/dag_builder` и `ui/packages/shared/ui-kit` - графический UI для сборки DAG;
- `rag_tools` - MCP/LangGraph tools;
- `temporal_examples` и `temporal_guide` - durable workflow patterns;
- `kafka_streams_examples` - event processing patterns;
- `vault_acl` - RBAC, glob policies, inline ACL, temporary grants;
- `vault_acl/keycloak_adapter.py` - Keycloak/OIDC bridge, `AuthenticatedPrincipal`, tenant routing, MFA;
- `authorization_system.md` - целостное описание access control design;
- `voice_bot` - задел для Telegram/voice interface.

Самая важная текущая задача: **связать эти блоки в одну вертикаль исполнения**, а не переписывать их заново.

## 4. Целевая схема

```mermaid
flowchart TD
    Channels["Web UI / Telegram / Voice / API / Smart Home Events"] --> Agent["Agent Runtime"]
    Agent --> Context["Memory / Dialog Context"]
    Agent --> Policy["Access Control Plane"]
    Policy --> ToolRegistry["Tool Registry"]
    ToolRegistry --> Temporal["Temporal Workflows"]
    Temporal --> PipelineEngine["Pipeline Engine / Dagster DSL"]
    PipelineEngine --> Dagster["Dagster Execution"]
    Dagster --> Modules["Domain Modules"]
    Modules --> Stores["Neo4j / Qdrant / Postgres / Redis / Artifact Store"]

    UI["DAG Builder / Knowledge UI"] --> Backend["UI Backend"]
    Backend --> PipelineEngine
    Backend --> ToolRegistry
    Backend --> Policy

    Keycloak["Keycloak / OIDC / MFA"] --> Policy
    ACL["vault_acl / grants / inline ACL"] --> Policy

    Temporal <--> EventBus["Kafka / Event Bus"]
    Agent <--> EventBus
    Backend <--> EventBus

    Policy --> ActionGateway["Safe Action Gateway"]
    ActionGateway --> External["Calendar / Smart Home / Notifications / Files"]
```

## 5. Основные слои

### 5.1 Channels

Входы в систему:

- web UI;
- DAG Builder;
- Knowledge UI;
- Telegram;
- voice interface;
- API;
- smart-home events;
- future desktop/mobile/browser extension.

Все каналы должны приводить пользователя к одному типу identity/context, а не реализовывать свои правила доступа.

### 5.2 Agent Runtime

Agent Runtime отвечает за:

- несколько одновременных диалогов;
- `dialog_id`, `user_id`, `tenant_id`, `correlation_id`;
- загрузку контекста пользователя;
- выбор tool;
- решение quick tool call vs long-running workflow;
- получение callback от Temporal/Kafka;
- возврат результата в правильный диалог;
- пользовательские уведомления о завершении задач и запросах подтверждения.

Агент не должен напрямую ходить в базы, vault или умный дом. Он действует через Tool Registry, Policy и Action Gateway.

### 5.3 Access Control Plane

Access Control Plane - один из центральных слоев системы.

Он объединяет:

- Keycloak/OIDC principal;
- tenant;
- MFA;
- роли;
- `vault_acl` path rules;
- inline ACL во frontmatter;
- temporary/permanent grants;
- purpose/action policy;
- approval workflows;
- audit;
- ACL inheritance для производных объектов;
- policy checks для tools, pipeline, agent runtime и action gateway.

Ключевой принцип из `authorization_system.md`: **Keycloak отвечает за человека, `vault_acl` отвечает за ресурс**.

Keycloak не должен хранить glob/path rules. `vault_acl` не должен знать, откуда пришла identity.

### 5.4 Tool Registry

Tool Registry превращает возможности системы в инструменты для LLM и UI.

Источники tools:

- статические tools из `rag_tools`;
- отдельные кодовые модули;
- pipeline YAML из `dagster_dsl`;
- MCP servers;
- wrappers внешних систем;
- action gateway commands.

Каждый tool должен иметь:

- имя;
- описание для LLM;
- JSON Schema параметров;
- output schema;
- policy metadata;
- side effects;
- dry-run capability;
- estimated duration;
- sync/async/runtime mode;
- required approvals;
- trace/audit settings.

### 5.5 Pipeline Engine

Pipeline Engine строится вокруг `dagster_dsl`.

Pipeline YAML должен стать центральным контрактом между:

- UI;
- backend;
- Dagster;
- Temporal;
- Tool Registry;
- Kafka trigger layer;
- Access Control Plane;
- audit/observability.

Старые YAML должны оставаться валидными. Новые секции добавляются как optional.

### 5.6 Temporal

Temporal нужен для процессов, которые живут во времени:

- долгие pipeline runs;
- ожидание approve/reject;
- retry;
- cancellation;
- compensation;
- status queries;
- callbacks в чат;
- workflow history;
- восстановление после падений.

Temporal не заменяет Dagster. Он управляет долгим бизнес-процессом, а Dagster исполняет data/ML DAG.

### 5.7 Dagster

Dagster нужен для:

- data/ML orchestration;
- assets;
- schedules;
- partitions;
- materialization metadata;
- asset checks;
- воспроизводимых processing pipelines.

Типовой pipeline:

```text
parse -> chunk -> summarize -> embed -> update graph -> build concepts -> reindex retrieval
```

### 5.8 Event Bus

Kafka/Redpanda используется как event backbone:

- `pipeline.trigger`;
- `pipeline.status`;
- `pipeline.result`;
- `approval.requested`;
- `approval.decided`;
- `agent.callback`;
- `vault.changed`;
- `graph.updated`;
- `user.feedback`;
- `home.event`;
- `calendar.changed`.

Kafka передает события, но не хранит долгую бизнес-логику. Долгое состояние держит Temporal.

### 5.9 Knowledge Core

Knowledge Core - мозг системы.

Он включает:

- Obsidian vault parser;
- document parser;
- chunking;
- embeddings;
- RAPTOR;
- summaries;
- entities;
- relations;
- concepts;
- hybrid retrieval;
- Neo4j graph;
- Qdrant vector store;
- provenance and lineage.

Граф знаний поверх Obsidian vault должен стать основным источником информации для решений ассистента.

### 5.10 Safe Action Gateway

Все действия во внешнем мире идут только через Action Gateway:

- calendar write;
- smart-home command;
- notification;
- file write;
- task creation;
- message sending;
- integration writeback.

Action Gateway обязан поддерживать:

- declared side effects;
- dry-run;
- policy check;
- autonomy level;
- approval when needed;
- audit;
- compensation or rollback plan, где возможно.

LLM не должен напрямую выполнять опасные действия.

## 6. Модель модулей

Базовая единица расширяемости - **кодовый модуль с явным контрактом**.

Пример: RAPTOR pipeline.

Модуль должен иметь:

- конфиги;
- Pydantic schemas;
- clear inputs/outputs;
- defaults;
- validation;
- unit/integration tests;
- возможность запуска независимо;
- adapter для Dagster step;
- adapter для Tool Registry;
- при необходимости adapter для MCP server;
- policy metadata;
- trace metadata.

Один и тот же модуль может использоваться несколькими способами:

```text
Code Module
  -> direct Python call
  -> Dagster step
  -> Pipeline YAML step
  -> LLM tool
  -> MCP tool/server
  -> Temporal activity
```

Такой подход позволяет строить сложные pipeline из модулей как из кубиков.

## 7. Pipeline YAML как центральный контракт

Текущий `dagster_dsl` уже поддерживает:

- name;
- config;
- metadata;
- steps;
- dependencies;
- inputs;
- outputs;
- callbacks;
- output refs вида `${{ steps.step_name.output_name }}`.

Рекомендуемое расширение:

```yaml
name: knowledge_update

metadata:
  owner: knowledge-team
  domain: personal_knowledge

tool:
  enabled: true
  name: update_knowledge_graph
  description: "Обновляет граф знаний и возвращает diff."
  estimated_duration: "5-30 min"

policy:
  mode: conservative
  dry_run: true
  require_approval:
    - update_graph
    - delete
    - external_action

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
    topic: vault.changed
    params:
      source_ids: "{{ event.source_ids }}"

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
    module: document_parser.parse
    config:
      input_dir: vault
    outputs:
      documents: list

  raptor:
    module: raptor_pipeline.run
    depends_on:
      - parse
    inputs:
      documents: "${{ steps.parse.documents }}"
```

Эта схема должна быть понятна UI, backend, Tool Registry, Temporal, Dagster и policy layer.

## 8. Контроль доступа

### 8.1 Базовая модель

Система авторизации состоит из четырех слоев:

- Directory layer - LDAP/FreeIPA/AD или база Keycloak;
- Federation layer - Keycloak realm `vault`, SSO, JWT, MFA, roles, tenant;
- Policy layer - `vault_acl`, path rules, inline ACL, grants;
- Telemetry layer - audit, logs, metrics.

В `habr` уже есть:

- `Permission`: `READ`, `WRITE`, `DELETE`, `CREATE`, `ALL`;
- `RuleResolver`;
- `VaultGatekeeper`;
- inline ACL во frontmatter;
- `GrantStore`;
- `KeycloakIdentityProvider`;
- `AuthenticatedPrincipal`;
- `TenantRouter`;
- `KeycloakGatekeeper`;
- `LoggingAuditLogger`.

### 8.2 Расширение для AI-системы

Файловых прав недостаточно. Нужны resource/action/purpose policies.

Ресурсы:

- `vault_file`;
- `chunk`;
- `embedding`;
- `summary`;
- `concept`;
- `graph_node`;
- `graph_edge`;
- `pipeline`;
- `tool`;
- `workflow`;
- `chat_message`;
- `generated_artifact`;
- `external_object`.

Действия:

- `read`;
- `write`;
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

"Можно прочитать файл" и "можно использовать этот файл для автономного решения в умном доме" - разные права.

### 8.3 Grants и approvals

Grant/approval flow должен быть реализован через Temporal:

```text
tool/pipeline/agent requests access
  -> Access Control Plane checks policy
  -> if denied but requestable, create AccessRequest
  -> owner receives approve/reject request
  -> Temporal waits for signal
  -> approved request creates AccessGrant
  -> original workflow resumes
  -> audit event is written
```

Минимальная модель:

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

## 9. Производные данные и наследование прав

Главный риск приватности - утечка через производные данные.

Права должны наследовать:

- chunks;
- embeddings;
- summaries;
- RAPTOR tree nodes;
- graph nodes;
- graph edges;
- concepts;
- cached answers;
- generated artifacts;
- tool outputs.

Правило: **производный объект не может быть видим шире своих источников**.

Если объект создан из нескольких источников, он должен:

- наследовать самый строгий ACL;
- или хранить composition/source refs и фильтроваться по источникам;
- или требовать отдельного review/approval.

Permission-aware retrieval должен фильтровать кандидатов до передачи контекста в LLM. Фильтрация после генерации ответа слишком поздняя.

## 10. Инкрементальное умное обновление

Knowledge graph должен обновляться инкрементально:

```text
vault file changed
  -> file hash / block hash check
  -> parse changed blocks only
  -> update affected chunks
  -> recompute affected embeddings
  -> update affected entities and relations
  -> mark summaries/concepts stale
  -> build graph update diff
  -> policy/approval check
  -> apply or reject
  -> publish graph.updated event
```

Нужны:

- stable block IDs;
- file hashes;
- block hashes;
- source refs;
- lineage;
- stale markers;
- graph update proposals;
- human review for uncertain updates;
- idempotency keys.

Минимальная metadata-модель производного объекта:

```text
derived_artifact_id
tenant_id
source_refs
source_hashes
created_by: human | agent | system
created_by_workflow_id
acl_labels
owner
confidence
review_status: draft | reviewed | approved | rejected
```

## 11. Multi-dialog и долгоживущие задачи

Каждый пользовательский запрос должен иметь:

- `dialog_id`;
- `user_id`;
- `tenant_id`;
- `correlation_id`;
- `workflow_id`, если стартует Temporal workflow;
- `pipeline_id`, если запускается pipeline;
- `trace_id`.

Типовой поток:

```text
User asks in chat
  -> Agent Runtime
  -> Policy check
  -> Tool Registry
  -> Temporal Workflow
  -> Dagster / dagster_dsl run
  -> status/result event
  -> callback to same dialog_id
```

Пользователь не должен ждать долгую задачу синхронно. Система должна уметь сказать: задача запущена, я вернусь в этот чат с результатом или запросом подтверждения.

## 12. Внутреннее модульное разбиение

На уровне implementation repo стоит выделить такие внутренние пакеты:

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

### `contracts`

Pydantic schemas, event contracts, typed IDs, errors, trace models, plugin interfaces.

### `knowledge_core`

RAPTOR, parsеры, retrieval, graph/vector stores, concept builder, lineage.

### `pipeline_engine`

`dagster_dsl`, schema validation, dry-run, pipeline runners, Dagster adapters.

### `durable_orchestrator`

Temporal workflows, activities, signals, approval workflows, compensation.

### `event_bus`

Kafka topics, event schemas, producers/consumers, idempotency.

### `tool_registry`

Static tools, dynamic pipeline-to-tool, MCP/LangGraph/OpenAI-compatible definitions.

### `agent_runtime`

Multi-dialog sessions, context loading, tool routing, callbacks.

### `access_control`

Keycloak, `vault_acl`, grants, purpose policies, derived ACL, audit.

### `ui_backend`

API для DAG Builder и Knowledge UI: steps, schemas, validation, dry-run, run, status, graph views.

### `connectors`

Obsidian, Habr, YouTube, calendar, email, finance, smart-home sources.

### `action_gateway`

Calendar writes, smart-home commands, notifications, file writes, safe external actions.

### `evals`

Golden questions, retrieval metrics, graph consistency checks, hallucination checks, regression suites.

### `infra`

Docker Compose, Temporal, Kafka/Redpanda, Keycloak, Dagster webserver, Neo4j, Qdrant, Postgres, Redis, observability.

## 13. Физические репозитории

Сейчас:

- `nothy` - product and architecture vault;
- `habr` - implementation monorepo.

Не стоит сразу дробить `habr` на много репозиториев. Сначала нужно получить рабочий end-to-end каркас.

Позже можно выделить:

- `nothy-infra` - deployment, observability, Helm/Ansible/Docker;
- `nothy-ui` - если UI получит отдельный lifecycle;
- `nothy-plugins` - внешние plugins/connectors/actions;
- `nothy-clients` - Telegram, voice, desktop, mobile, browser extension.

Критерий выделения: отдельный release lifecycle, независимая команда или независимый runtime.

## 14. Первый вертикальный срез

Первый архитектурный milestone:

```text
Pipeline YAML
  -> validate
  -> dry-run
  -> PolicyDecision
  -> Temporal PipelineWorkflow
  -> dagster_dsl execution
  -> status query
  -> callback event
  -> callback into dialog_id
  -> audit/trace
```

Definition of Done:

- можно получить список registered steps;
- можно собрать pipeline YAML в UI или вручную;
- YAML валидируется;
- dry-run показывает порядок исполнения;
- pipeline запускается как Temporal workflow;
- workflow запускает `dagster_dsl`;
- статус доступен через API/query;
- результат возвращается callback-событием;
- callback привязан к `dialog_id`;
- dangerous action требует approval;
- решения пишутся в audit/trace.

Этот срез доказывает главную гипотезу: **visual/typed pipeline -> durable execution -> callback into dialog -> policy and audit**.

## 15. Рекомендуемый порядок развития

1. Зафиксировать `contracts`: pipeline run, status, result, trace, policy decision, approval request, callback event.
2. Расширить Pipeline YAML optional-секциями `tool`, `policy`, `autonomy`, `runtime`, `triggers`, `observability`.
3. Сделать минимальный UI backend: steps, schema, validate, dry-run, run, status.
4. Реализовать Temporal `PipelineWorkflow`.
5. Подключить `AuthenticatedPrincipal` и `PolicyDecision` к запуску pipeline/tool.
6. Реализовать Temporal workflow для `AccessRequest`.
7. Сделать Tool Registry: static tools + pipeline-as-tool.
8. Подключить Agent Runtime с `dialog_id` и callback routing.
9. Добавить Kafka/Redpanda после in-memory callback MVP.
10. Начать smart-home/calendar с read-only ingestion, затем dry-run, затем approval actions.

## 16. Архитектурные инварианты

- `nothy` хранит продуктовую и архитектурную правду.
- `habr` хранит implementation.
- RAG является модулем, а не всей системой.
- Pipeline YAML является центральным контрактом.
- Module не равен Dagster task: модуль независим, Dagster step - adapter.
- Temporal и Dagster используются вместе, но отвечают за разные задачи.
- Kafka передает события, но не хранит long-running state.
- Keycloak не знает пути vault.
- `vault_acl` не знает Keycloak.
- Производные данные наследуют права источников.
- Agent не выполняет внешние действия напрямую.
- Smart-home и calendar write идут только через Action Gateway.
- Permission-aware retrieval фильтрует контекст до LLM.
- Любое опасное действие имеет dry-run, audit и при необходимости approval.
- Evals являются частью архитектуры, а не поздним украшением.

## 17. Преимущества архитектуры

- Позволяет начать с текущего RAPTOR/Habr pipeline и постепенно вырасти до персонального ассистента.
- Поддерживает расширяемость через модули, tools, MCP и pipeline-as-tool.
- Дает устойчивую модель долгих задач через Temporal.
- Сохраняет сильную data/ML orchestration модель через Dagster.
- Позволяет строить сложные пайплайны графически.
- Сохраняет безопасность за счет Keycloak, `vault_acl`, grants, approval и audit.
- Поддерживает multi-dialog UX.
- Позволяет подключать умный дом без прямой передачи опасных действий LLM.
- Делает knowledge graph настоящим мозгом системы, а не просто поисковым индексом.

## 18. Основные риски

- Слишком много инфраструктуры сразу: Temporal, Dagster, Kafka, Keycloak, Neo4j, Qdrant, UI, MCP.
- Pipeline YAML может стать слишком тяжелым.
- ACL для производных данных сложнее, чем ACL для файлов.
- Инкрементальное обновление графа требует аккуратной lineage-модели.
- Smart-home actions опасны без строгого Action Gateway.
- RAG quality не гарантируется архитектурой без evals.
- GraphQL Federation может быть преждевременной для MVP.

Снижение рисков: идти вертикальными срезами, держать схемы версионированными, добавлять секции YAML как optional, начинать с простого backend API, а не сразу со всей инфраструктуры.

## 19. Итог

Целевая архитектура:

```text
Product Vault: nothy
Implementation Monorepo: habr

Channels
  -> Agent Runtime
  -> Access Control Plane
  -> Tool Registry
  -> Temporal Workflows
  -> Pipeline Engine / Dagster DSL
  -> Domain Modules
  -> Knowledge Graph / Vector Store / Artifact Store

Event Bus connects long-running and external events.
Keycloak and vault_acl protect identity and resources.
Temporal handles durable state and approvals.
Dagster handles reproducible data/ML execution.
Pipeline YAML is the central contract.
Action Gateway protects external actions.
Knowledge graph over Obsidian vault is the system brain.
```

Самый важный следующий шаг: **собрать первый вертикальный срез `Pipeline YAML -> validate/dry-run -> PolicyDecision -> Temporal workflow -> dagster_dsl run -> status/callback -> audit`**.

