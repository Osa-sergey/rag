# Obsidian Vault Core: пошаговая карта ядра, ACL, lineage и multi-user режима

Дата: 2026-05-04  
Статус: план первого архитектурного направления после фиксации общей архитектуры  
Связанные документы:

- `D:\vault\project_live\PARA\projects\nothy\docs\general_architecture.md`
- `D:\repo\airflow\habr\authorization_system.md`
- `D:\repo\airflow\habr\vault_parser\README.md`
- `D:\repo\airflow\habr\vault_acl\README.md`

## 1. Зачем начинать с Obsidian Vault Core

Obsidian vault должен стать первичным источником персонального знания. Если поверх него строятся graph, vector index, RAPTOR, agent memory, календарные решения и умный дом, то сначала нужно сделать надежную обвязку вокруг vault:

- единый способ читать файлы;
- единый способ видеть, что разрешено конкретному пользователю;
- стабильные идентификаторы файлов и блоков;
- lineage от исходника до chunks, embeddings, summaries и graph nodes;
- controlled write path;
- audit всех чтений, обработок и изменений;
- возможность подключить будущий ACL-модуль, Keycloak, grants и Temporal approvals без переписывания парсера.

Главная идея: **vault parser не должен становиться системой авторизации**. Парсер читает и структурирует то, что ему дали. Решение "можно ли дать" принимает отдельный слой.

## 2. Целевая роль нового ядра

Новый слой условно называем `obsidian_vault_core`.

Он отвечает за:

- inventory vault;
- чтение файлов через policy-aware API;
- разбиение markdown на стабильные блоки;
- извлечение frontmatter, tags, wiki links, sections, tasks;
- связывание файлов с owners, tenants, visibility и ACL labels;
- выдачу данных только через `PrincipalContext`;
- фиксацию provenance и lineage;
- инкрементальное обновление;
- безопасные изменения через dry-run/diff/approval;
- подготовку данных для RAPTOR, graph, vector store и agent runtime.

Он не отвечает за:

- login/password;
- хранение пользователей;
- окончательную IAM-модель;
- реализацию Keycloak;
- финальный внешний ACL-модуль;
- генерацию embeddings;
- LLM reasoning;
- выполнение smart-home actions.

## 3. Базовая схема слоев

```mermaid
flowchart TD
    Client["Agent / UI / Pipeline / API"] --> VaultAPI["Obsidian Vault Core API"]
    VaultAPI --> IdentityPort["Identity Port"]
    VaultAPI --> PolicyPort["Policy Port"]
    VaultAPI --> Inventory["Vault Inventory"]
    VaultAPI --> Parser["Vault Parser Adapter"]
    VaultAPI --> Blocks["Block & SourceRef Service"]
    VaultAPI --> Lineage["Lineage Store"]
    VaultAPI --> Audit["Audit Sink"]
    VaultAPI --> WriteGuard["Write Guard"]

    IdentityPort -. "MVP" .-> LocalIdentity["Local Principal"]
    IdentityPort -. "Later" .-> Keycloak["Keycloak / OIDC"]

    PolicyPort -. "MVP" .-> LocalPolicy["Local ACL Adapter"]
    PolicyPort -. "Later" .-> ACLModule["Dedicated ACL Module"]
    PolicyPort -. "Later" .-> Grants["Grants / Temporal Approval"]

    Parser --> ExistingParser["habr/vault_parser"]
    LocalPolicy --> ExistingAcl["habr/vault_acl"]

    Blocks --> Derived["Derived Artifacts Registry"]
    Derived --> Knowledge["Graph / Vector / RAPTOR"]
```

## 4. Главный принцип интеграции

Все внешние механизмы подключаются через порты:

```text
IdentityProviderPort
PolicyDecisionPort
GrantRequestPort
AuditSinkPort
LineageStorePort
VaultStoragePort
EventPublisherPort
```

На первом этапе можно сделать простые локальные реализации:

- `LocalIdentityProvider`;
- `VaultAclPolicyAdapter`;
- `InMemoryGrantRequestPort`;
- `FileOrSQLiteAuditSink`;
- `SQLiteLineageStore`;
- `LocalFileSystemVaultStorage`.

Позже их можно заменить:

- `KeycloakIdentityProvider`;
- отдельным `ACLServiceClient`;
- `TemporalGrantWorkflowClient`;
- `PostgresAuditSink`;
- `PostgresLineageStore`;
- S3/WebDAV/Git-backed vault storage.

Код ядра должен зависеть от интерфейсов, а не от Keycloak или конкретной реализации ACL.

## 5. Минимальные доменные контракты

### 5.1 PrincipalContext

```text
PrincipalContext
  principal_id
  principal_type: human | agent | service | workflow
  display_name
  tenant_id
  roles
  groups
  auth_level
  mfa
  delegated_by
  session_id
  dialog_id
  workflow_id
```

Для MVP `principal_id` можно задавать вручную или брать из локального конфига. После Keycloak он будет приходить из JWT.

### 5.2 VaultResource

```text
VaultResource
  resource_id
  resource_type: vault_file | vault_folder | block | generated_artifact
  vault_id
  tenant_id
  path
  owner_id
  visibility
  sensitivity
  acl_labels
  frontmatter_acl
  content_hash
  metadata_hash
  created_at
  updated_at
```

`resource_id` не должен быть просто путем. Путь может измениться. Для MVP можно считать `resource_id = hash(vault_id + normalized_path)`, а позже добавить persistent registry.

### 5.3 VaultBlock

```text
VaultBlock
  block_id
  resource_id
  path
  heading_path
  block_type: frontmatter | heading | paragraph | list_item | task | code | table
  ordinal
  text_hash
  content
  source_range
  acl_labels
```

`block_id` должен быть достаточно стабильным для инкрементального обновления. На первом этапе можно использовать `hash(resource_id + heading_path + ordinal + normalized_text)`, позже добавить Obsidian block anchors `^id`.

### 5.4 PolicyRequest

```text
PolicyRequest
  principal
  resource_ref
  action
  purpose
  context
  requested_at
```

Примеры `action`:

- `read`;
- `write`;
- `delete`;
- `create`;
- `process`;
- `embed`;
- `summarize`;
- `extract_entities`;
- `update_graph`;
- `use_for_decision`;
- `export`;
- `share_with_agent`.

Примеры `purpose`:

- `user_answer`;
- `knowledge_update`;
- `calendar_planning`;
- `smart_home_decision`;
- `debug`;
- `evaluation`;
- `backup`.

### 5.5 PolicyDecision

```text
PolicyDecision
  allowed
  decision: allow | deny | request_approval
  reason
  matched_rules
  required_approval_from
  max_scope
  ttl
  obligations
```

`obligations` могут требовать:

- audit;
- dry-run;
- source citation;
- no_persist;
- no_llm_context;
- approval_before_write;
- redact_sensitive_fields.

### 5.6 SourceRef

```text
SourceRef
  vault_id
  resource_id
  path
  block_id
  heading_path
  source_range
  content_hash
  acl_snapshot_id
```

Каждый chunk, summary, graph node, graph edge и answer citation должен ссылаться на `SourceRef`.

### 5.7 DerivedArtifact

```text
DerivedArtifact
  artifact_id
  artifact_type: chunk | embedding | summary | concept | graph_node | graph_edge | answer | pipeline_output
  tenant_id
  source_refs
  source_hashes
  inherited_acl_labels
  owner_id
  created_by
  created_by_type: human | agent | service | workflow
  workflow_id
  review_status: draft | reviewed | approved | rejected
  confidence
```

Правило: производный артефакт не может быть видим шире своих источников.

### 5.8 AuditEvent

```text
AuditEvent
  event_id
  event_type
  principal_id
  tenant_id
  resource_ref
  action
  purpose
  decision
  workflow_id
  dialog_id
  correlation_id
  timestamp
```

Audit не должен ломать основной flow, но событие должно быть записано синхронно или хотя бы гарантированно поставлено в durable queue.

## 6. Уровни доступа и видимости

Для первого приближения нужны не только роли, но и простые labels.

Рекомендуемые поля frontmatter:

```yaml
---
owner: user:alex
tenant: personal
visibility: private
sensitivity: normal
acl:
  - users: [user:alex]
    permissions: [read, write]
ai:
  allow_processing: true
  allow_embedding: true
  allow_summary: true
  allow_decision_use: false
derived:
  inherit_acl: strict
review_status: human
---
```

Возможные `visibility`:

- `private` - только владелец;
- `shared` - явно выданные доступы;
- `project` - участники проекта;
- `team` - группа или команда;
- `public` - доступно всем внутри tenant;
- `system` - служебные материалы;
- `secret` - повышенная защита, обычно MFA/approval.

Возможные `sensitivity`:

- `low`;
- `normal`;
- `personal`;
- `confidential`;
- `secret`.

На MVP эти labels могут конвертироваться в локальные policy rules. Позже они станут входом для отдельного ACL-модуля.

## 7. Коннекторы и адаптеры

### 7.1 VaultStorageConnector

Отвечает за физический доступ к vault.

MVP:

- local filesystem;
- normalized paths;
- read file;
- list files;
- stat;
- content hash.

Позже:

- Git-backed history;
- WebDAV;
- S3/object storage;
- remote vault;
- encrypted storage.

### 7.2 VaultParserConnector

Адаптер над существующим `habr/vault_parser`.

Он должен:

- читать markdown;
- извлекать frontmatter;
- извлекать wiki links;
- извлекать tags;
- извлекать tasks;
- отдавать структурированные notes;
- не принимать решений доступа.

### 7.3 PolicyConnector

Порт для проверки прав.

MVP:

- адаптер над `vault_acl`;
- поддержка `read/write/delete/create`;
- простая трансляция `process/embed/summarize` в `read + purpose`.

Позже:

- отдельный ACL-модуль;
- purpose policy;
- derived artifact policy;
- delegated permissions;
- row/field/block-level policy;
- external action policy.

### 7.4 IdentityConnector

MVP:

- локальный principal из конфига или тестового токена;
- roles/groups из YAML.

Позже:

- Keycloak JWT;
- MFA;
- tenant claim;
- service accounts;
- token exchange for Telegram/voice bot;
- workflow identity for Temporal.

### 7.5 GrantConnector

MVP:

- in-memory/file-based request;
- ручное approve в CLI/API.

Позже:

- Temporal workflow;
- callbacks в чат;
- owner approval UI;
- TTL;
- revoke;
- audit.

### 7.6 LineageConnector

MVP:

- SQLite или JSONL;
- хранит source refs, artifact refs, hashes.

Позже:

- Postgres;
- Neo4j lineage subgraph;
- integration with graph/vector stores.

### 7.7 AuditConnector

MVP:

- structured JSONL;
- event per policy decision;
- event per read/write/process/update.

Позже:

- Loki;
- ClickHouse;
- Kafka;
- SIEM;
- anomaly detection.

### 7.8 EventConnector

MVP:

- in-memory events;
- simple JSONL event log.

Позже:

- Kafka/Redpanda topics:
  - `vault.file_changed`;
  - `vault.resource_indexed`;
  - `vault.policy_decision`;
  - `vault.access_requested`;
  - `vault.access_granted`;
  - `vault.artifact_created`;
  - `vault.graph_update_proposed`.

## 8. API ядра vault

Минимальный public API:

```text
list_resources(principal, filters, purpose) -> list[VaultResource]
get_resource(principal, resource_ref, action, purpose) -> VaultResourceView
read_file(principal, path, purpose) -> VaultFileContent
read_blocks(principal, path, purpose) -> list[VaultBlock]
parse_file(principal, path, purpose) -> ParsedVaultDocument
prepare_for_processing(principal, resource_refs, purpose) -> ProcessingBatch
request_access(principal, resource_ref, actions, purpose, reason) -> AccessRequest
dry_run_write(principal, patch, purpose) -> VaultPatchPreview
apply_write(principal, patch, purpose, approval_ref) -> VaultWriteResult
record_artifact(principal, artifact, source_refs, purpose) -> DerivedArtifact
```

Важное правило: RAG/RAPTOR/Graph builder должны получать данные через `prepare_for_processing`, а не читать файлы напрямую.

## 9. Пошаговый план разработки

### Этап 0. Подготовить область работ

Цель: создать отдельную папку/пакет будущего ядра и не смешивать его с текущим `vault_parser`.

Результат:

- `obsidian_vault_core` как новый модуль или папка;
- отдельные contracts;
- test fixtures с маленьким vault;
- README с границами ответственности.

### Этап 1. Resource inventory

Цель: научиться строить индекс файлов vault без ACL.

Сделать:

- scan `.md` files;
- normalize paths;
- вычислить content hash;
- определить note type;
- сохранить `VaultResource`;
- добавить `vault_id`;
- добавить `resource_id`.

Проверка:

- список файлов стабилен;
- переупорядочивание scan не меняет ids;
- excluded folders поддерживаются конфигом.

### Этап 2. Metadata extraction

Цель: извлечь metadata без принятия решений доступа.

Сделать:

- frontmatter reader;
- tags extractor;
- wiki links extractor;
- owner/tenant/visibility/sensitivity extractor;
- adapter над `vault_parser`;
- raw metadata snapshot.

Проверка:

- parser корректно читает daily/weekly/monthly/person notes;
- unknown frontmatter не теряется;
- invalid frontmatter не ломает весь scan.

### Этап 3. Local identity и local policy

Цель: ввести `PrincipalContext` и policy port до Keycloak.

Сделать:

- `PrincipalContext`;
- `PolicyRequest`;
- `PolicyDecision`;
- `PolicyDecisionPort`;
- `LocalIdentityProvider`;
- `VaultAclPolicyAdapter` поверх существующего `vault_acl`;
- маппинг `read/write/delete/create`;
- временный маппинг `process/embed/summarize -> read`.

Проверка:

- один и тот же file list разный для разных principals;
- denied resource не попадает в `list_resources`;
- denied read не возвращает content.

### Этап 4. Permission-aware read API

Цель: запретить прямое чтение vault для следующих слоев.

Сделать:

- `read_file(principal, path, purpose)`;
- `read_blocks(principal, path, purpose)`;
- `parse_file(principal, path, purpose)`;
- audit policy decision;
- errors: denied, requestable, not_found.

Проверка:

- все чтения проходят через policy;
- audit пишет decision;
- parser получает только разрешенный content.

### Этап 5. Stable block model

Цель: получить SourceRef для будущих chunks, graph nodes и summaries.

Сделать:

- markdown block splitter;
- heading path;
- source range;
- block hash;
- block id;
- mapping file -> blocks;
- block-level metadata.

Проверка:

- изменение одного блока не пересоздает все block ids;
- heading rename ожидаемо меняет affected subtree;
- SourceRef можно сохранить и восстановить.

### Этап 6. Lineage store

Цель: сохранять происхождение производных данных.

Сделать:

- `SourceRef`;
- `DerivedArtifact`;
- `LineageStorePort`;
- MVP storage SQLite/JSONL;
- `record_artifact`;
- связь artifact -> source refs.

Проверка:

- любой chunk/summary/test artifact имеет source refs;
- можно найти все artifacts, зависящие от файла;
- можно найти все sources для artifact.

### Этап 7. ACL inheritance for derived artifacts

Цель: не допустить утечки через производные данные.

Сделать:

- inherited ACL labels;
- strict inheritance policy;
- artifact visibility resolver;
- pre-LLM retrieval filter;
- `can_use_artifact(principal, artifact, purpose)`.

Проверка:

- artifact из secret source не виден viewer;
- artifact из нескольких sources наследует самый строгий ACL;
- retrieval не возвращает запрещенные chunks.

### Этап 8. Audit and trace

Цель: сделать каждое важное действие объяснимым.

Сделать:

- `AuditEvent`;
- audit sink;
- correlation_id;
- dialog_id;
- workflow_id;
- event types:
  - `vault.resource_listed`;
  - `vault.resource_read`;
  - `vault.policy_decision`;
  - `vault.artifact_created`;
  - `vault.write_dry_run`;
  - `vault.write_applied`;
  - `vault.access_requested`.

Проверка:

- можно восстановить цепочку "кто, зачем, что прочитал";
- artifact связан с workflow/dialog;
- denied decisions тоже логируются.

### Этап 9. Write Guard

Цель: любые изменения vault делать через controlled path.

Сделать:

- patch model;
- dry-run preview;
- diff;
- write policy check;
- optional approval ref;
- backup before write;
- apply write;
- write audit.

Проверка:

- agent не может писать напрямую;
- dangerous write требует approval;
- patch можно показать пользователю до применения;
- можно понять, кто изменил файл и почему.

### Этап 10. Incremental update

Цель: обновлять только изменившиеся части vault.

Сделать:

- file hash registry;
- block hash registry;
- change scan;
- affected resources;
- affected derived artifacts;
- stale markers;
- `vault.file_changed` event;
- graph update proposal.

Проверка:

- изменение одного файла помечает только связанные artifacts;
- unchanged files не перерасчитываются;
- stale artifacts можно найти и обновить.

### Этап 11. Integration with RAPTOR/Graph/Vector

Цель: все knowledge pipelines должны читать через vault core.

Сделать:

- `prepare_for_processing`;
- batches with source refs;
- ACL-filtered chunks;
- record chunks/embeddings/summaries as `DerivedArtifact`;
- graph nodes/edges with source refs;
- vector payload with ACL labels.

Проверка:

- Qdrant payload содержит source refs и ACL labels;
- Neo4j nodes/edges содержат provenance;
- retrieval фильтрует до LLM.

### Этап 12. Grants and Temporal approvals

Цель: запрашивать доступ у владельца объекта.

Сделать:

- `AccessRequest`;
- `request_access`;
- MVP file/in-memory grant;
- adapter boundary for Temporal;
- later `AccessRequestWorkflow`;
- callbacks by `dialog_id`;
- TTL grants;
- revoke.

Проверка:

- denied-but-requestable возвращает request path;
- owner approve создает grant;
- original workflow can resume;
- audit сохраняет approve/reject.

### Этап 13. Keycloak integration

Цель: заменить локальную identity на реальный OIDC principal.

Сделать:

- adapter к `vault_acl/keycloak_adapter.py`;
- JWT validation;
- role mapping;
- tenant claim;
- MFA flag;
- service account identity;
- bot token exchange позже.

Проверка:

- локальный policy слой не меняется;
- `PrincipalContext` заполняется из Keycloak;
- multi-tenant routing работает;
- роли не дублируются в production `policy.yaml`.

### Этап 14. UI and owner workflows

Цель: сделать доступы и lineage видимыми человеку.

Сделать:

- resource detail page;
- "почему я вижу/не вижу";
- access request inbox;
- approve/reject;
- graph lineage view;
- generated artifacts review;
- stale artifacts list;
- graph update diff.

Проверка:

- владелец видит запросы доступа;
- пользователь видит статус запроса;
- reviewer видит source refs перед approve graph update.

## 10. Первый вертикальный срез

Самый маленький полезный end-to-end:

```text
Local Principal
  -> list visible vault files
  -> read allowed file
  -> split into blocks
  -> create test derived artifact
  -> inherit ACL from source
  -> write lineage
  -> write audit
```

Definition of Done:

- есть маленький fixture vault;
- есть два пользователя с разным доступом;
- `list_resources` возвращает разные списки;
- denied file нельзя прочитать;
- разрешенный file парсится;
- blocks получают stable-ish ids;
- artifact получает source refs;
- artifact наследует ACL;
- audit показывает read/process decision.

Это даст рабочий фундамент для RAPTOR, graph update и future Keycloak.

## 11. Рекомендуемая структура будущего модуля

```text
obsidian_vault_core/
  __init__.py
  contracts/
    identity.py
    resources.py
    policy.py
    lineage.py
    audit.py
    events.py
  ports/
    identity_provider.py
    policy_decision.py
    grant_request.py
    vault_storage.py
    lineage_store.py
    audit_sink.py
    event_publisher.py
  adapters/
    local_identity.py
    local_fs_storage.py
    vault_parser_adapter.py
    vault_acl_policy_adapter.py
    jsonl_audit_sink.py
    sqlite_lineage_store.py
    keycloak_identity_adapter.py      # later
    acl_service_adapter.py            # later
    temporal_grant_adapter.py         # later
  services/
    inventory_service.py
    metadata_service.py
    visibility_service.py
    block_service.py
    read_service.py
    write_guard.py
    lineage_service.py
    incremental_update_service.py
  tests/
    fixtures/
      vault_small/
```

## 12. Что важно не сломать

- Не смешивать parser и authorization.
- Не давать pipelines читать Obsidian files напрямую.
- Не привязывать vault core жестко к Keycloak.
- Не считать path единственным идентификатором ресурса.
- Не создавать embeddings/summaries без source refs.
- Не отдавать LLM контекст до permission filtering.
- Не применять write без dry-run и policy check.
- Не хранить пользователей в двух местах после появления Keycloak.
- Не делать permanent grants по умолчанию.
- Не расширять видимость производных данных шире источников.

## 13. Ближайшие задачи

1. Создать skeleton `obsidian_vault_core` в implementation repo.
2. Завести contracts: `PrincipalContext`, `VaultResource`, `VaultBlock`, `PolicyRequest`, `PolicyDecision`, `SourceRef`, `DerivedArtifact`, `AuditEvent`.
3. Сделать fixture vault с несколькими файлами и разной видимостью.
4. Реализовать inventory без ACL.
5. Подключить local identity и local policy adapter.
6. Реализовать permission-aware read API.
7. Добавить block splitter и source refs.
8. Добавить JSONL audit.
9. Добавить SQLite/JSONL lineage MVP.
10. Подготовить adapter boundary для Keycloak и будущего ACL-модуля.

## 14. Итог

Начинать стоит не с Keycloak и не с большого ACL-сервиса, а с правильного **vault core boundary**:

```text
Obsidian files
  -> Vault Inventory
  -> Principal-aware Read API
  -> Policy Port
  -> Block/SourceRef model
  -> Lineage
  -> Derived ACL inheritance
  -> Audit
  -> Incremental update
```

Так мы получим ядро, которое сначала работает локально и просто, а затем естественно принимает отдельный ACL-модуль, Keycloak, Temporal approvals, graph/vector stores и multi-user UI.

