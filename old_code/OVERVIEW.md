# OVERVIEW — AI RAG Orchestrator

Обзор репозитория `d:/repo/airflow/habr/` — проекта по построению модульной RAG-платформы с визуальным конструктором пайплайнов, оркестрацией через Dagster, событийной интеграцией через Kafka и экспозицией пайплайнов как LLM-инструментов.

> Документ построен от архитектурного видения автора (10 пунктов) — каждое видение сопоставлено с существующим кодом, зрелостью и пробелами.

---

## 1. Архитектурные слои

```
┌──────────────────────────────────────────────────────────────┐
│  UI (React/pnpm)         ui/apps/dag_builder, knowledge_base │
├──────────────────────────────────────────────────────────────┤
│  LLM Tools               rag_tools (MCP + LangGraph)         │
├──────────────────────────────────────────────────────────────┤
│  Оркестрация             dagster_dsl (YAML + Python DSL)     │
│                          + dagster_examples, temporal_*,     │
│                          + kafka_streams_examples (faust)    │
├──────────────────────────────────────────────────────────────┤
│  Обработка (бизнес-лог)  document_parser, raptor_pipeline,   │
│                          concept_builder, topic_modeler,     │
│                          retrieval, vault_parser, voice_bot  │
├──────────────────────────────────────────────────────────────┤
│  Хранилища               stores (Neo4j + Qdrant), Postgres,  │
│                          MongoDB, Redis                      │
├──────────────────────────────────────────────────────────────┤
│  Контракты и инфра       interfaces, cli_base, vault_acl     │
└──────────────────────────────────────────────────────────────┘
```

---

## 2. Модули бизнес-логики

### 2.1 [document_parser/](document_parser/) — парсер документов
HTML / Markdown / CSV → структурированный YAML (иерархический AST блоков: заголовки, абзацы, списки, ссылки).

- Ключевые файлы: [structurizer.py](document_parser/structurizer.py), [text_extractor.py](document_parser/text_extractor.py), [links_extractor.py](document_parser/links_extractor.py), [__main__.py](document_parser/__main__.py)
- API: `process_md_file()`, `process_csv()`, `html_to_ast()`; CLI — `parse-csv`, `parse-md`, `extract-text`
- Потребители: `rag_tools.tools._ensure_yaml()`, `dagster_dsl.module_steps.document_parser_steps`
- Зрелость: **mature**
- Видение: **п.1** (core Python module), **п.2** (Dagster steps)

### 2.2 [raptor_pipeline/](raptor_pipeline/) — RAPTOR + Knowledge Graph
Рекурсивное абстрактивное суммирование chunks → дерево саммари, embeddings в Qdrant, узлы Article/Keyword/Topic в Neo4j.

- Ключевые файлы: [pipeline.py](raptor_pipeline/pipeline.py), [chunker/hybrid_chunker.py](raptor_pipeline/chunker/), [raptor/](raptor_pipeline/raptor/), [summarizer/llm_summarizer.py](raptor_pipeline/summarizer/), [knowledge_graph/](raptor_pipeline/knowledge_graph/), [inspect_tree.py](raptor_pipeline/inspect_tree.py), [inspect_graph.py](raptor_pipeline/inspect_graph.py)
- DI через `dependency_injector`; CLI — `python -m raptor_pipeline run|validate|show-config`
- Потребители: `rag_tools.tools.raptor_process()`, `dagster_dsl.module_steps.raptor_pipeline_steps`
- Зрелость: **mature** — крупнейший модуль, inspect-утилиты для отладки
- Видение: **п.1, п.2, п.6**

### 2.3 [vault_parser/](vault_parser/) — парсер Obsidian-волта
Чтение/запись daily/weekly/monthly заметок: задачи, метаданные, сон/энергия, recurrence.

- Ключевые файлы: [parser.py](vault_parser/parser.py), [models.py](vault_parser/models.py), [writer/](vault_parser/writer/) (DailyNoteEditor), [__main__.py](vault_parser/__main__.py)
- API: `VaultParser.parse_day/week()`, `DailyNoteEditor.update_task()`
- Потребители: `voice_bot.integrations.obsidian_tasks`, `rag_tools.tools.vault_*`, `dagster_dsl.module_steps.vault_parser_steps`
- Зрелость: **mature**
- Видение: **п.1, п.2, п.8** (разграничение чтения/обработки — парсер читает, vault_acl гейтит)

### 2.4 [concept_builder/](concept_builder/) — кластеризация ключевых слов в концепты
BFS/DFS обход статей → cosine-кластеризация keywords → LLM-описания → cross-article relations.

- Ключевые файлы: [processor.py](concept_builder/processor.py), [article_selector.py](concept_builder/article_selector.py), [concept_clusterer.py](concept_builder/concept_clusterer.py), [keyword_describer.py](concept_builder/keyword_describer.py), [relation_builder.py](concept_builder/relation_builder.py), [inspector.py](concept_builder/inspector.py)
- API: `CrossArticleProcessor.dry_run()`, `.process()`
- Потребители: `rag_tools.tools.concept_*`, `dagster_dsl.module_steps.concept_builder_steps`
- Зрелость: **WIP** — алгоритмы есть, меньше интеграций чем у RAPTOR
- Видение: **п.1, п.2**

### 2.5 [retrieval/](retrieval/) — гибридный RAG-поиск
BM25 (лексический) + embeddings (семантика) + обход графа Neo4j; query rephrase, ранжирование, top-k.

- Ключевые файлы: [retriever.py](retrieval/retriever.py), [models.py](retrieval/models.py), [__main__.py](retrieval/__main__.py)
- API: `Retriever.search(query, top_k)`; CLI — `search`, `reindex`
- Потребители: `rag_tools.tools.rag_search()`
- Зрелость: **mature**
- Видение: **п.1, п.6**

### 2.6 [topic_modeler/](topic_modeler/) — BERTopic-моделирование тем
Обучение BERTopic на статьях, создание `:Topic`-узлов в Neo4j, связи `[:BELONGS_TO_TOPIC]`.

- Ключевые файлы: [modeler.py](topic_modeler/modeler.py), [metadata_loader.py](topic_modeler/metadata_loader.py), [__main__.py](topic_modeler/__main__.py)
- CLI — `python -m topic_modeler mode=train|add_article`
- Зрелость: **mature**
- Видение: **п.1**

### 2.7 [voice_bot/](voice_bot/) — Telegram-бот с интеграциями
Aiogram-бот: распознавание речи (GigaAM) → intent classifier (embeddings) → FSM → интеграции (Firefly III finances, Obsidian tasks).

- Ключевые файлы: [bot.py](voice_bot/bot.py), [intent_classifier/classifier.py](voice_bot/intent_classifier/), [integrations/firefly_iii/](voice_bot/integrations/), [integrations/obsidian_tasks/](voice_bot/integrations/), [transcriber.py](voice_bot/transcriber.py), [containers.py](voice_bot/containers.py)
- Зависимости: `vault_parser.DailyNoteEditor`, Hydra-конфиги
- Зрелость: **mature**
- Видение: **п.1**; частично **п.9** (TG-транспорт есть, но связи с `D:/repo/plagins/gemini-console` нет)

### 2.8 [stores/](stores/) — общий слой персистентности
- [graph_store.py](stores/graph_store.py) — Neo4j-обёртка (cypher, upsert-паттерны)
- [vector_store.py](stores/vector_store.py) — Qdrant-обёртка (search/upsert)
- Используется **всеми** обрабатывающими модулями

---

## 3. Оркестрация и DSL

### 3.1 [dagster_dsl/](dagster_dsl/) — декларативный DSL для пайплайнов ⭐
Ядро п.2 видения. Регистрирует модули как шаги, собирает их в пайпы (YAML или Python-контекстный менеджер), транслирует в `@job`/`@asset` Dagster.

- [pipeline_builder.py](dagster_dsl/pipeline_builder.py) — `pipeline()` контекст, `PipelineBuilder`
- [steps.py](dagster_dsl/steps.py) — `StepRegistry`, `StepDefinition`, executor
- [yaml_loader.py](dagster_dsl/yaml_loader.py) — YAML + `${{ step output }}` рефы
- [pipeline_runner.py](dagster_dsl/pipeline_runner.py) — in-process run
- [job_factory.py](dagster_dsl/job_factory.py) — → Dagster `@job`
- [contexts.py](dagster_dsl/contexts.py) — PipelineContext / StepContext
- [callbacks.py](dagster_dsl/callbacks.py) — retry, alerting, success/failure hooks
- [config_utils.py](dagster_dsl/config_utils.py) — Hydra merge / deep merge / валидация
- [module_steps/](dagster_dsl/module_steps/) — регистрация шагов для всех модулей (document_parser, raptor, concept_builder, retrieval, vault_parser, topic_modeler)
- [cli.py](dagster_dsl/cli.py) — `dagster-dsl` CLI
- [examples/full_pipeline.py](dagster_dsl/examples/)

```python
from dagster_dsl import pipeline, run_pipeline
with pipeline("my_job") as p:
    parse  = p.step("document_parser.parse_csv", input_file="data.csv")
    raptor = p.step("raptor_pipeline.run").after(parse)
run_pipeline(p)
```

Зрелость: **mature**. Видение: **п.2** ✅, **п.3** 🔄 (DSL есть, визуальный биндинг из UI — отдельная задача).

### 3.2 [dagster_examples/](dagster_examples/) — референсы Dagster
ex01 assets/jobs, ex02 resources/io, ex03 sensors/queues (Kafka-паттерны), ex04 schedules/partitions, ex05 metadata catalog, ex06 Temporal integration.

### 3.3 [temporal_examples/](temporal_examples/) — Temporal durable execution
ex01 workflow basics, ex02 activity patterns, ex03 signals/queries, ex04 child workflows, ex05 saga compensation, ex06 timers/schedules. In-memory тесты — сервер не нужен.

### 3.4 [kafka_streams_examples/](kafka_streams_examples/) — Faust-паттерны
ex01 smart triggers, ex02 stream enrichment (ACL routing), ex03 anomaly detection, ex04 fan-in, ex05 habit detection, ex06 feedback loop. **Примеры, не интегрированы** в основной пайплайн.

Видение: **п.4, п.5** 🔄 — паттерны есть, нужна связка с `dagster_dsl` (Kafka sensor + topic-triggered jobs) и реальным брокером.

---

## 4. RAG Tools — экспозиция пайпов как LLM-инструментов

### [rag_tools/](rag_tools/) ⭐ (п.6 видения)
Асинхронные обёртки над всеми модулями с Pydantic I/O, экспозиция через **MCP (FastMCP)** и **LangGraph @tool**.

- [tools.py](rag_tools/tools.py) — core async функции: `raptor_process`, `concept_build/expand/dry_run`, `rag_search`, `vault_parse/list_tasks/search/add_task`, `topic_train/predict`, `parse_document`, `list_articles/concepts`, `vault_check_access`
- [mcp_server.py](rag_tools/mcp_server.py) — FastMCP сервер, CLI `rag-mcp`
- [langgraph_tools.py](rag_tools/langgraph_tools.py) — LangChain `@tool`-декораторы
- [bootstrap.py](rag_tools/bootstrap.py) — `ToolContext` (DI для всех модулей)
- [schemas.py](rag_tools/schemas.py) — 50+ Pydantic I/O моделей
- [formatters.py](rag_tools/formatters.py) — форматирование выводов для LLM

Зрелость: **mature**. Блокирующие операции оборачиваются в `asyncio.to_thread()`.

---

## 5. ACL и Vault-интеграция

### [vault_acl/](vault_acl/) (п.7, п.8 видения)
RBAC для файлов волта: глобальные YAML-политики + inline ACL во frontmatter, TTL-гранты, priority-based конфликт-резолюция, glob-паттерны.

- [engine.py](vault_acl/engine.py) — `RuleResolver` (core-алгоритм)
- [gatekeeper.py](vault_acl/gatekeeper.py) — высокоуровневый `VaultGatekeeper` (can_read/can_write/filter_readable)
- [models.py](vault_acl/models.py) — Permission flags, AclPolicy, AccessRule, UserIdentity
- [loader.py](vault_acl/loader.py) — YAML-парсер политик
- [frontmatter.py](vault_acl/frontmatter.py) — inline ACL из markdown
- [grants.py](vault_acl/grants.py) — жизненный цикл запросов доступа (PENDING → APPROVED → EXPIRED)
- [ALGO.md](vault_acl/ALGO.md) — описание алгоритма
- [interfaces/vault_acl.py](interfaces/vault_acl.py) — `BaseAccessResolver` ABC

Потребители: `voice_bot.integrations.obsidian_tasks`, `rag_tools.tools.vault_check_access`.

Зрелость: **mature в изоляции**, но **Keycloak-интеграции нет** — работает с локальными идентификаторами, без OIDC-федерации. Это главный разрыв с п.7.

---

## 6. UI и контракты

### 6.1 [ui/](ui/) — React-монорепо (pnpm)
- [apps/dag_builder/](ui/apps/dag_builder/) — React Flow canvas для визуальной сборки пайпов
- [apps/knowledge_base/](ui/apps/knowledge_base/) — просмотр графа Neo4j / результатов поиска
- [packages/](ui/packages/) — общие компоненты
- [storybook/](ui/storybook/) — галерея и тесты
- Стек: **pnpm**, **Tailwind**, **Storybook**, **TypeScript**, **React Flow**

Зрелость: **WIP**. Canvas и компоненты есть, **связь с `dagster_dsl` backend-ом (экспорт YAML, каталог шагов из `StepRegistry`) отсутствует или не найдена**.

### 6.2 [interfaces/](interfaces/) — ABC-контракты
`BaseChunker`, `BaseEmbedder`, `BaseGraphStore`, `BaseVectorStore`, `BaseKnowledgeGraphBuilder`, `BaseSummarizer`, `BaseConceptBuilder`, `BaseVaultParser`, `BaseAccessResolver`. Обеспечивают dependency inversion.

### 6.3 [cli_base/](cli_base/) — общий CLI-фундамент
Hydra+Pydantic config loading, common commands (validate, show-config), logging, dynamic class resolution.

---

## 7. Инфраструктура

### 7.1 [docker-compose.yml](docker-compose.yml) — локальные сервисы
| Сервис | Порт | Роль |
|---|---|---|
| **qdrant** | 6333 | Vector DB (embeddings) |
| **neo4j** | 7474 / 7687 | Knowledge graph |
| **postgres** | 5432 | Реляционное хранилище |
| **pgadmin** | 5050 | UI для Postgres |
| **mongo** | 27017 | Document store |
| **mongo-express** | 8081 | UI для Mongo |
| **redis-stack** | 6379 / 8001 | Redis + RedisJSON + RediSearch |

**Нет**: Kafka, Temporal, Dagster webserver, Keycloak — запускаются вне compose или отсутствуют.

### 7.2 [pyproject.toml](pyproject.toml)
Пакеты в wheel: `document_parser`, `raptor_pipeline`, `vault_parser`, `voice_bot`, `dagster_dsl`, `rag_tools`, `temporal_examples`, `kafka_streams_examples`.

CLI-скрипты: `dagster-dsl = "dagster_dsl.cli:main"`, `rag-mcp = "rag_tools.mcp_server:main"`.

Ключевые группы зависимостей: **LLM/RAG** (langchain, langgraph, sentence-transformers, tiktoken), **Orchestration** (dagster, dagster-webserver, temporalio), **Streaming** (faust-streaming), **Vector/Graph** (qdrant-client, neo4j), **Config** (hydra-core, omegaconf, pydantic), **Voice** (aiogram, gigaam), **DI** (dependency-injector).

---

## 8. Документы-спецификации

### [architecture_ai_orchestrator.md](architecture_ai_orchestrator.md)
4-слойная модель:
1. **Dagster Steps** — модули регистрируются как `@asset`/`@op` через `StepRegistry`
2. **UI DAG Builder** — пользователь собирает пайп, сохраняет как YAML
3. **Tool for LLM** — pipeline + описание → JSON Schema → LLM может вызвать
4. **Auto-trigger Kafka** — пайпы триггерятся на события (`articles.new`, `schedule.daily`)

ACL проверяется на трёх уровнях: UI, Agent, Kafka consumer. mem0 — для персонализации контекста пользователя.

Фазы: **Phase 1** Tool Registry + Kafka topics; **Phase 2** Agent + ACL + mem0; **Phase 3** Temporal + human-in-the-loop.

### [nrag_analysis.md](nrag_analysis.md)
Анализ по требованиям nrag: policy engine (conservative mode, allowlist, dry-run), traceability (sources, confidence, logic chain), self-learning (feedback → mem0 → retrain), human-in-loop (Temporal signals), connector patterns (retry/dedup/versioning), три уровня автономности (manual / notify / auto).

---

## 9. Маппинг видения → состояние реализации

| # | Видение | Модули | Статус | Комментарий |
|---|---|---|---|---|
| **1** | Python-модули (document_parser, raptor, vault) | document_parser, raptor_pipeline, vault_parser, concept_builder, retrieval, topic_modeler, voice_bot, stores | ✅ | Все ядра реализованы с CLI и DI |
| **2** | Регистрация как шаги Dagster | dagster_dsl + module_steps/ | ✅ | StepRegistry + авто-регистрация |
| **3** | UI для сборки пайпов из шагов | ui/apps/dag_builder | 🔄 | React Flow canvas есть, связь с dagster_dsl/StepRegistry не обнаружена |
| **4** | Колбэки + Kafka между пайпами | kafka_streams_examples, dagster_dsl.callbacks | 🔄 | Callbacks в DSL есть, Kafka — только примеры, не связаны с пайпами |
| **5** | Запуск графа по графу / по событию топика | dagster_examples/ex03, kafka_streams_examples/ex01–02 | 🔄 | Паттерны есть, production-биндинга нет |
| **6** | Пайпы → Tools для LLM | rag_tools (MCP + LangGraph) | ✅ | MCP-сервер, LangGraph-обёртки, Pydantic I/O |
| **7** | ACL + Keycloak | vault_acl | 🟡 | ACL-движок зрелый; **Keycloak/OIDC-интеграции нет** |
| **8** | Разделение чтения и обработки .md | vault_parser + vault_acl | ✅ | Парсер читает, gatekeeper гейтит |
| **9** | Antigravity через TG-клиент `D:/repo/plagins/gemini-console` | (вне репо: gemini-console + gemini-tg-bot) | 🟡 | Обе стороны существуют как автономные инструменты (см. §13), но не связаны с habr — нет импортов rag_tools, Kafka, Dagster |
| **10** | Развитие UI и модулей | ui/ + all | 🔄 | Активная разработка (апрель 2026) |

---

## 10. Критические пробелы и TODO

### Что точно отсутствует
- **Keycloak / OIDC-федерация** для `vault_acl` — п.7 наполовину
- **Kafka sensor в dagster_dsl** — топик-триггерные job'ы не связаны с основным пайплайном
- **Temporal server wiring** — примеры работают in-memory, реального коннекта нет
- **UI → dagster_dsl bridge** — экспорт canvas → YAML, каталог шагов из `StepRegistry`
- **Tool Description Editor** (Phase 1 из architecture_ai_orchestrator.md) — нет способа пометить пайплайн как LLM-tool с описанием/JSON Schema
- **LLM Agent + mem0** (Phase 2) — контекст-стор и агент-оркестратор
- **Policy layer** (из nrag_analysis.md) — conservative mode, allowlist, dry-run
- **Интеграция с `D:/repo/plagins/gemini-console` + `gemini-tg-bot`** (п.9) — оба модуля существуют (см. §13), но живут автономно; нет моста к `rag_tools`/Kafka/Dagster

### Что уже неплохо закрыто
- Data-ядро (document_parser, raptor, retrieval, stores) — production-ready
- Dagster DSL — YAML + Python + callbacks + Hydra-конфиги
- `rag_tools` — полная экспозиция через MCP/LangGraph
- `vault_acl`-движок — RBAC, inline ACL, grants, priority resolution
- Референсные паттерны (kafka/temporal/dagster examples) готовы к копированию

---

## 11. Кросс-модульные связи (карта зависимостей)

```
document_parser ──────► raptor_pipeline ──► stores (Neo4j + Qdrant)
                              │                    ▲
                              ├────────────────────┤
                              ▼                    │
                         retrieval, concept_builder, topic_modeler
                              │
                              ▼
                         rag_tools ─┬─► mcp_server (MCP)
                              ▲      └─► langgraph_tools
                              │
vault_parser ─► vault_acl ────┘
     │
     └─► voice_bot (Telegram + intent + integrations)

dagster_dsl.module_steps ──registers──► ALL modules above
dagster_dsl ──orchestrates──► in-process / Dagster @job
```

Все обрабатывающие модули опираются на `stores`, `interfaces` и `cli_base`. `dagster_dsl` — единая точка сборки пайпов. `rag_tools` — единая точка экспозиции наружу (LLM/MCP).

---

## 12. Порядок развития (предложение на основе видения)

Если двигаться по видению, естественная последовательность:

1. **UI ↔ dagster_dsl bridge** — экспорт canvas в YAML + подтяг каталога шагов из `StepRegistry` (закрывает п.3)
2. **Kafka sensor в dagster_dsl** — `@sensor` слушает топик, запускает job (закрывает п.4, п.5)
3. **Tool descriptor layer** — пометка пайпа как LLM-tool, генерация JSON Schema, регистрация в `rag_tools` (расширяет п.6)
4. **Keycloak connector для vault_acl** — OIDC-резолвер `UserIdentity` (закрывает п.7)
5. **gemini-console integration** — мост между `gemini-tg-bot` (WebSocket на :9600) и `rag_tools`/Dagster, см. §13 (закрывает п.9)
6. **Policy + mem0** — слои из `architecture_ai_orchestrator.md` Phase 2

---

## 13. Внешний плагин-слой — `D:/repo/plagins/`

Отдельная директория **вне** `habr/`, содержащая инструменты для удалённого управления AI-агентами (Google Antigravity) через Telegram. Два модуля отсюда напрямую относятся к п.9 видения (`gemini-console` + `gemini-tg-bot`), остальные — справочные/демонстрационные.

### 13.1 Терминология

- **Antigravity** — проприетарный AI Agent Panel от Google внутри VSCode (не LLM сам по себе, а IDE-оболочка вокруг агентов). Артефакты и план хранятся в `~/.gemini/antigravity/brain/`.
- **gemini-console** — VSCode-расширение (TypeScript), делающее Antigravity удалённо управляемым: выставляет WebSocket-мост и обрабатывает команды.
- **gemini-tg-bot** — Python Telegram-клиент (aiogram), подключающийся к этому WebSocket.

Вместе они = «TG-клиент для antigravity», на который ссылается п.9 видения.

### 13.2 [gemini-console/](D:/repo/plagins/gemini-console/) — VSCode ↔ удалённый клиент

**Назначение.** VSCode-расширение, которое превращает Antigravity Agent Panel в удалённо управляемый сервис. Поднимает WebSocket-сервер на `ws://127.0.0.1:9600`, маршрутизирует чат-сообщения в `vscode.lm` (или fallback на Gemini HTTP API), обрабатывает команды над файлами/редактором/терминалом/артефактами и умеет программно нажимать Accept/Reject на шагах агента (`antigravity.agent.acceptAgentStep`).

**Стек.** TypeScript / Node.js (VSCode Extension API, ws, esbuild, VSIX).

**Ключевые файлы:**
- [extension.ts](D:/repo/plagins/gemini-console/src/extension.ts) — entry point, регистрация команд, жизненный цикл сервера, broadcast file-save событий
- [server.ts](D:/repo/plagins/gemini-console/src/server.ts) — WebSocket-сервер, multi-client, опциональная token-аутентификация, маршрутизация сообщений
- [ai-bridge.ts](D:/repo/plagins/gemini-console/src/ai-bridge.ts) — dual-mode chat: `vscode.lm` first → Gemini HTTP streaming fallback
- [console.ts](D:/repo/plagins/gemini-console/src/console.ts) — псевдо-терминал в VSCode с историей и ANSI
- [router.ts](D:/repo/plagins/gemini-console/src/router.ts) — dispatch: chat vs slash-command
- [handlers/index.ts](D:/repo/plagins/gemini-console/src/handlers/index.ts) — 25+ обработчиков: файл I/O, редактор (insert/replace line ranges), запуск терминалов, артефакты/планы, workspace introspection

**Протокол.**
```json
{"type":"chat", "message":"..."}
{"type":"command", "command":"file.read", "args":{"path":"..."}}
```
Ответы — стримящиеся чанки JSON.

**Возможности.** read/write/list/search файлов; open/insert/replace в редакторе; spawn команд в новых терминалах; чтение и запись implementation plan + brain-артефактов; программное Accept/Reject шагов Antigravity; стриминговый чат.

**Зрелость.** Early Alpha (v0.1.0) — собирается в VSIX, базовая функциональность есть, production-обкатки нет (нет recovery для дропнутых коннектов, требует client-side retry).

### 13.3 [gemini-tg-bot/](D:/repo/plagins/gemini-tg-bot/) — Telegram-клиент поверх gemini-console

**Назначение.** Aiogram-бот, форвардящий сообщения Telegram ↔ WebSocket-мост gemini-console. Предоставляет команды для работы с файлами, проектами, артефактами, планом; умеет одобрять шаги агента через inline-кнопки (распознаёт тег `[NEEDS_APPROVAL]` в ответах агента).

**Стек.** Python 3 + `aiogram` + `websockets` + `python-dotenv`.

**Ключевые файлы:**
- [bot.py](D:/repo/plagins/gemini-tg-bot/bot.py) — dispatcher, команды (/start, /files, /plan, /projects, /artifacts, /status, /accept, /reject), security middleware, логирование активности
- [ws_client.py](D:/repo/plagins/gemini-tg-bot/ws_client.py) — async WS-клиент с exponential backoff (до 30s)
- [keyboards.py](D:/repo/plagins/gemini-tg-bot/keyboards.py) — inline-клавиатуры для approval, файлов, артефактов, планов

**Запуск.** `python bot.py` — требует `.env` с `BOT_TOKEN` и (опционально) `ALLOWED_USER_ID`. Зависит от того, что `gemini-console` уже поднял сервер на `127.0.0.1:9600`.

**Возможности.** Форвард чатов (стриминг кусками до 4000 символов), browse workspace файлов, создание проектов (генерит `README.md`), context-path, который префиксится к последующим промптам (хранится в `user_context.json`), approval-workflow через PowerShell auto-click на Alt+Enter в окне Antigravity, просмотр плана и артефактов, allowlist пользователей.

**Зрелость.** MVP / early beta — рабочий, но хардкод user id в `user_context.json`, single-threaded dispatch, нет production-метрик.

### 13.4 [.agents/rules/tg-integration.md](D:/repo/plagins/.agents/rules/tg-integration.md) — правила для агента в TG-режиме

YAML-frontmatter + Markdown. Запрещает агенту триггерить нативные VSCode-approval попапы (их не видно в Telegram): вместо этого агент должен спрашивать разрешение разговорно и прикладывать тег `[NEEDS_APPROVAL]`, ожидая подтверждения пользователя до `run_command` с `SafeToAutoRun: true`. Запрещены shell-редиректы и `rm -rf` — только `write_to_file` и нормальные file-tools.

**Зачем знать.** Этот паттерн approval-через-тег — кандидат на переиспользование в habr (human-in-the-loop из Phase 2 architecture_ai_orchestrator.md) и в `voice_bot`.

### 13.5 Прочее в `plagins/` (нерелевантно основной архитектуре)

- [selfhost/README.md](D:/repo/plagins/selfhost/README.md) — подборка Docker-контейнеров для homelab (Nginx, Traefik, Pi-hole, Grafana, Nextcloud, Jellyfin, HA, Postgres, Redis, Gitea). Справочник, не код. Может пригодиться для локального деплоя стека habr.
- [test/](D:/repo/plagins/test/) — примеры деплоя ClearML (альтернативный MLOps-оркестратор) в Minikube: [clearml_tutorial.md](D:/repo/plagins/test/clearml_tutorial.md), [clearml_config.py](D:/repo/plagins/test/clearml_config.py), [train.py](D:/repo/plagins/test/train.py), [pipeline_example.py](D:/repo/plagins/test/pipeline_example.py), [dataset_versioning.py](D:/repo/plagins/test/dataset_versioning.py). ClearML = альтернатива Dagster; полезно как референс паттернов experiment tracking.
- [t1/calculator.py](D:/repo/plagins/t1/calculator.py) — тривиальный CLI-калькулятор, toy-пример.

### 13.6 Текущая схема (plagins изолированы от habr)

```
Telegram user
     │
     ▼
gemini-tg-bot/bot.py  ──(aiogram)──►  ws_client.py
                                            │ (WebSocket :9600)
                                            ▼
                              gemini-console/server.ts
                                            │
                              router.ts + handlers/*
                                            │
                                    ai-bridge.ts
                                            │
                        vscode.lm  /  Gemini HTTP API
                                            │
                              Antigravity Agent Panel
                                            │
                         ~/.gemini/antigravity/brain/
```

Ни одна сторона **не ссылается** на `habr/rag_tools`, `habr/dagster_dsl`, `habr/vault_acl`. Kafka-клиента в plagins нет. Это автономный стек для удалённого контроля Antigravity.

### 13.7 Точки интеграции с habr (по п.9 и смежным)

Естественные швы, если двигать видение:

1. **gemini-tg-bot → rag_tools (MCP-клиент).** Добавить в бот клиент MCP (`rag-mcp` уже поднимается из `rag_tools`). Команда типа `/rag search <query>` идёт не в Antigravity, а в habr и возвращает результаты гибридного поиска.
2. **file-save events → Kafka → Dagster.** `gemini-console` уже броадкастит `file.saved`; если это форвардить в Kafka-топик, соответствующие `dagster_dsl`-пайпы могут триггериться автоматически (закрывает часть п.4/п.5).
3. **Approval-bridge → Temporal human-in-the-loop.** Паттерн `[NEEDS_APPROVAL]` из `.agents/rules/tg-integration.md` — готовый контракт для Temporal-сигналов одобрения из Phase 3.
4. **Alternative transport для voice_bot.** `voice_bot` сейчас — отдельный aiogram-бот для финансов/задач. `gemini-tg-bot` — отдельный aiogram-бот для Antigravity. Их можно объединить (один bot token, роутинг по intent) или оставить раздельно, но подключить `voice_bot` к WebSocket-мосту для тех же возможностей.
5. **ACL гейт в WebSocket handlers.** Перед выполнением `file.read`/`file.write` в `gemini-console` — дёргать `vault_acl` gatekeeper (через HTTP/MCP обёртку), чтобы не читать закрытые файлы волта (связывает п.7 с п.9).

---

*Документ актуален на 2026-04-15. Ветка `master`, последний релевантный коммит — [af1a9af](#) (voice_bot rename + intent_classifier). Секция §13 описывает внешнюю директорию `D:/repo/plagins/`, которая не версионируется вместе с habr.*
