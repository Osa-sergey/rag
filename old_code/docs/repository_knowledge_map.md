# Репозиторий RAG — полная карта знаний

> Документ собран из анализа кодовой базы и существующей документации.
> Дата: 2026-05-05

---

## 1. Назначение репозитория

Репозиторий `rag` — монорепозиторий платформы **Nothy/Habr**: AI Agent Orchestrator поверх персонального защищённого Knowledge Graph. Ядро — RAG-пайплайн (RAPTOR + Knowledge Graph), но архитектура позиционирует систему шире: оркестратор действий, контекстный помощник, платформа для модулей (Obsidian Vault, голосовой бот, ACL и т.д.).

**Два уровня архитектуры:**
- `nothy` — продуктовый vault (контракты, спецификации)
- `habr` — реализация (этот монорепозиторий)

---

## 2. Слои архитектуры (из final_architecture_overview)

```
Channels → Agent Runtime → Memory/Context → Policy Layer → Tool Registry
→ Temporal Workflows → Dagster → Domain Modules → Stores → Safe Action Gateway
```

**Pipeline YAML** — центральный контракт между UI, backend, Dagster, Temporal, Tool Registry.

---

## 3. Модули монорепозитория

### 3.1 raptor_pipeline — RAPTOR-пайплайн

**Назначение:** Иерархическая обработка документов — chunking → RAPTOR tree (GMM кластеризация + LLM-суммаризация) → извлечение ключевых слов и связей → сохранение в Qdrant + Neo4j.

**Ключевые классы:**
- `RaptorPipeline` (`pipeline.py`) — главный оркестратор
- `RaptorTreeBuilder` (`raptor/tree_builder.py`) — GMM + BIC → LLM-суммаризация, итеративная по уровням
- `RaptorNode` — dataclass: node_id, text, embedding, level, children_ids, article_id

**Пайплайн process_file():**
1. Загрузка YAML → чанкинг
2. RAPTOR tree (leaves → GMM clusters → LLM summaries → повтор)
3. Извлечение ссылок (link texts → "protected" keywords)
4. Извлечение ключевых слов (batched)
5. Рафайнмент ключевых слов (2-pass: batch refine → cross-batch dedup)
6. Извлечение связей (batched)
7. Article summary (root summaries + orphan leaves)
8. Сохранение в Qdrant + Neo4j
9. Token tracking

**Embeddings:** `sergeyzh/BERTA` (dim=768), провайдеры: HuggingFace, Ollama, DeepSeek

**CLI:** `python -m raptor_pipeline run|inspect-tree|inspect-graph`

**Зависимости:** Hydra+OmegaConf, Click, dependency-injector, LangChain Structured Output

---

### 3.2 concept_builder — Граф кросс-статейных концептов

**Назначение:** Объединение семантически близких ключевых слов из разных статей в кросс-статейные концепты с версионированием и LLM-верификацией.

**Ключевые модели (`models.py`):**
- `KeywordContext` — ключевое слово в контексте статьи (word, article_id, category, confidence, chunk_ids, description, embedding)
- `ConceptNode` — кросс-статейный концепт с версионированием (evolve() → новая версия), concept_group_id, canonical_name, domain, source_articles, keyword_words
- `ExpandResult` — результат expand-матчинга: v_direct (cosine), v_llm (LLM-verified), user choice
- `CrossRelation` — связь между концептами (source, target, predicate, confidence)

**Компоненты:**
| Компонент | Файл | Назначение |
|-----------|-------|------------|
| Processor | `processor.py` | Главный оркестратор: build / expand / dry-run |
| ArticleSelector | `article_selector.py` | BFS/DFS обход REFERENCES-графа |
| KeywordDescriber | `keyword_describer.py` | LLM-описание ключевого слова (dual-context: broad + detail) |
| ConceptClusterer | `concept_clusterer.py` | Greedy + HDBSCAN кластеризация keyword → concept |
| RelationBuilder | `relation_builder.py` | LLM-извлечение CrossRelation между концептами |
| Inspector | `inspector.py` | Concept → Keywords → chunk_ids → chunk texts (provenance tracing) |
| TokenTracker | `token_tracker.py` | Учёт LLM-токенов |

**Версионирование концептов:**
- `ConceptNode.evolve()` создаёт новую версию с новым UUID, incremented version
- Пользователь выбирает: original / v_direct / v_llm
- INSTANCE_OF ребро с article_similarities (JSON {article_id: cosine_similarity})

**CLI:** `python -m concept_builder build|expand|dry-run|inspect-concept|trace-keyword|list-concepts|add-concept`

**Конфиг (`schemas.py`):** similarity_threshold=0.85, min_keyword_confidence=0.8, max_prompt_tokens=3000

---

### 3.3 retrieval — Мульти-источниковый поиск

**Назначение:** Поиск по RAPTOR-чанкам, концептам и кросс-связям с multi-query генерацией и дедупликацией.

**Ключевой класс:** `MultiSourceRetriever`

**Алгоритм:**
1. Multi-query: оригинальный запрос + 2-3 LLM-перефразированных варианта
2. Параллельный векторный поиск по 3 коллекциям Qdrant (chunks, concepts, cross_relations)
3. Дедупликация с отслеживанием hit_count (сколькими запросами найден)
4. Neo4j обогащение: CROSS_RELATED_TO связи + разрешение имён концептов
5. Рейтинг: score × hit_count (мульти-запросные хиты бустятся)

**Модели (`models.py`):** ChunkResult, ConceptResult, RelationResult, RetrievalResult

**CLI:** `python -m retrieval search "query" --top-k N --no-rephrase --level L`

---

### 3.4 topic_modeler — Тематическое моделирование

**Назначение:** BERTopic-обучение на коллекции статей, обнаружение топиков, создание `:Topic` в Neo4j.

**Алгоритм:** BERTA embeddings → UMAP → HDBSCAN → KeyBERT → Neo4j Topic nodes

**Neo4j Schema:**
```
(:Article {id, title, author, reading_time, complexity, labels, tags, hubs})
(:Topic   {id, label, top_keywords})
(:Article)-[:BELONGS_TO_TOPIC {confidence}]->(:Topic)
```

**CLI:** `python -m topic_modeler train|add-article|validate|show-config`

**Зависимости:** bertopic, umap-learn, hdbscan, sentence-transformers

---

### 3.5 document_parser — Парсинг документов

**Назначение:** HTML/Markdown → структурированный YAML с иерархической ID-нумерацией блоков.

**Компоненты:**
| Файл | Назначение |
|------|------------|
| `structurizer.py` | HTML/Markdown → AST → YAML с иерархическими ID |
| `text_extractor.py` | Извлечение текста по диапазону ID |
| `links_extractor.py` | Извлечение ссылок и изображений |
| `utils.py` | Проверка ID-последовательности |

**CLI:** `python -m document_parser parse-csv|parse-md|extract-text|extract-assets|list-ids|check-ids|validate|show-config`

---

### 3.6 vault_parser — Obsidian Vault парсер

**Назначение:** Извлечение задач, метрик сна/энергии, структурированного контента из Obsidian-заметок. Реестр людей для разделения персон и wiki-ссылок.

**Извлекаемые данные:**
- **Daily notes:** SleepData (14 полей), EnergyData (4 поля), задачи с приоритетами/рекурренцией/персонами
- **Weekly notes:** задачи, фокус, достижения, инсайты
- **Monthly notes:** динамика, достижения, самооценка

**Задачи (VaultTask):** статус, приоритет, даты (scheduled/start/due/completion), рекурренция, time_slot, wiki_links, people, tags

**People Registry:** загрузка из `people/` — персоны + группы, fuzzy matching, разделение @people и 🔗wiki_links

**Редактор (writer/):** DailyNoteEditor — CRUD задач, сон/энергия/фокус, рекурренция

**CLI:** `python -m vault_parser list-tasks|search|stats|wellness|people|edit|parse|validate|show-config`

---

### 3.7 vault_acl — Access Control List

**Назначение:** RBAC + детализированные исключения для доступа к файлам в vault.

**Компоненты:**
| Файл | Назначение |
|------|------------|
| `models.py` | AclPolicy, AccessRule, UserIdentity, Permission (битовые флаги: READ/WRITE/DELETE/CREATE/ALL) |
| `engine.py` | RuleResolver — ядро, вычисляет победившее правило для каждого бита прав |
| `gatekeeper.py` | VaultGatekeeper — фасад (can_read, can_write, filter_readable) |
| `loader.py` | YAML → AclPolicy |
| `frontmatter.py` | Inline ACL из YAML-заголовков markdown |
| `grants.py` | AccessRequest/AccessGrant/GrantStore — система запросов доступа с TTL |
| `keycloak_adapter.py` | Интеграция с Keycloak |

**Приоритеты:** глобальные правила (0-100) → inline frontmatter (200) → гранты (250). Принцип "deny wins".

**CLI:** `python -m vault_acl check-access|filter-files|validate|show-config`

---

### 3.8 dagster_dsl — Декларативный DSL для Dagster

**Назначение:** Определение пайплайнов как YAML или Python-код с автоматической валидацией и runtime-подстановкой.

**Ключевые механики:**
- **StepOutputRef:** `${{ steps.<step_id>.<output_key> }}` — декларативная передача выходов между шагами
- **Двухфазная валидация:** compile-time (ссылки, типы) + runtime (Pydantic ре-валидация после подстановки)
- **Custom Step Contexts:** неявная передача сложных объектов через ContextVars + ExitStack
- **inputs секция:** семантическое разделение данных (inputs) и конфигурации (config)

**Зарегистрированные модули:**
| Модуль | Шаги |
|--------|-------|
| document_parser | parse_csv |
| raptor_pipeline | run |
| concept_builder | run |
| retrieval | search |
| topic_modeler | train, add_article |
| vault_parser | parse, list_tasks, search, stats, wellness, add_task, update_task, delete_task, create_note |
| vault_acl | check_access, filter_files |

---

### 3.9 rag_tools — Инструменты для AI-агентов

**Назначение:** Pydantic I/O схемы + async-функции + LangGraph @tool + MCP-сервер.

**Компоненты:**
| Файл | Назначение |
|------|------------|
| `schemas.py` | Pydantic Input/Output для всех инструментов |
| `tools.py` | Async core functions (raptor_process, concept_build, concept_expand, rag_search, ...) |
| `langgraph_tools.py` | LangChain @tool обёртки |
| `mcp_server.py` | FastMCP сервер (stdio / SSE transport) |
| `formatters.py` | Форматирование результатов для LLM |
| `bootstrap.py` | ToolContext — DI для инструментов |

**Инструменты:** raptor_process, concept_build, concept_expand, concept_dry_run, rag_search, concept_inspect, list_articles, list_concepts, add_concept, trace_keyword

---

### 3.10 voice_bot — Голосовой Telegram-бот

**Назначение:** Aiogram 3.x бот: voice → STT → intent classify → LLM extract → inline keyboard → Firefly III API / Obsidian.

**Компоненты:**
| Файл | Назначение |
|------|------------|
| `bot.py` | Aiogram handlers с FSM confirmation UI |
| `extractor.py` | LLM-извлечение структурированных данных |
| `intent_classifier/` | Классификация намерений |
| `integrations/` | Firefly III (финансы) + Obsidian Tasks |
| `transcriber.py` | Speech-to-text |
| `date_parser.py` | Парсинг дат из голосовых команд |
| `storage.py` | Персистентность |

---

### 3.11 ui — Web-интерфейс

**Технологии:** pnpm monorepo, Next.js, Tailwind, Storybook

**Приложения:** dag_builder, knowledge_base
**Общий пакет:** shared

---

### 3.12 guides и examples

| Директория | Содержание |
|------------|------------|
| `temporal_guide/` | 7-частный туториал по Temporal (workflows, activities, signals, saga, timers) |
| `temporal_examples/` | 6 примеров Temporal-воркфлоу |
| `kafka_streams_examples/` | 6 примеров (smart triggers, enrichment, anomaly detection, fan-in, habit detection, feedback loop) |
| `keycloak_guide/` | Настройка Keycloak + docker-compose |
| `killbill_guide/` | Туториал по Killbill |

---

## 4. Инфраструктурные модули

### 4.1 interfaces — Абстрактные базовые классы

**Файлы по доменам:**

| Файл | ABC |
|------|-----|
| `embeddings.py` | BaseEmbeddingProvider |
| `stores.py` | BaseGraphStore, BaseVectorStore |
| `chunker.py` | BaseChunker |
| `summarizer.py` | BaseSummarizer |
| `knowledge_graph.py` | BaseKeywordExtractor, BaseKeywordRefiner, BaseRelationExtractor |
| `vault_parser.py` | BaseVaultParser, BaseNoteEditor, BaseDailyNoteEditor, BaseWellnessEditor |
| `concept_builder.py` | BaseArticleSelector, BaseKeywordDescriber, BaseConceptClusterer, BaseConceptInspector |

Все ABC re-exported через `interfaces/__init__.py`.

### 4.2 stores — Конкретные хранилища

| Файл | Класс | База |
|------|-------|------|
| `graph_store.py` | Neo4jGraphStore | BaseGraphStore |
| `vector_store.py` | QdrantVectorStore | BaseVectorStore |

### 4.3 cli_base — Общий CLI-инфра

| Файл | Назначение |
|------|------------|
| `config_loader.py` | Hydra → pydantic bridge |
| `common_commands.py` | validate, show-config |
| `class_resolver.py` | resolve_class() — динамическая загрузка по dotted path с issubclass проверкой |
| `config_utils.py` | Утилиты конфигурации |
| `logging.py` | Настройка логирования |

---

## 5. Knowledge Graph Schema (Neo4j)

### Узлы

```
(:Article {id, article_name, version})
(:Keyword {word})
(:Concept {id, concept_group_id, canonical_name, domain, description,
           source_articles, version, is_active, run_id, is_manual})
(:Topic   {id, label, top_keywords})
```

### Рёбра

```
(:Article)-[:HAS_KEYWORD {confidence, description, chunk_ids}]->(:Keyword)
(:Article)-[:REFERENCES]->(:Article)
(:Keyword)-[:INSTANCE_OF {article_similarities}]->(:Concept)
(:Concept)-[:CROSS_RELATED_TO {predicate, description, confidence}]->(:Concept)
(:Concept)-[:EVOLVED_TO]->(:Concept)
(:Article)-[:BELONGS_TO_TOPIC {confidence}]->(:Topic)
```

### INSTANCE_OF article_similarities

JSON-мапа `{article_id: cosine_similarity}` на ребре INSTANCE_OF — связывает Keyword с Concept с весом из каждой статьи.

---

## 6. Vector Store (Qdrant)

### Коллекции

| Коллекция | Содержание | Payload |
|-----------|------------|---------|
| `raptor_chunks` | RAPTOR-чанки (все уровни) | node_id, article_id, level, text |
| `concepts` | Концепты (embedding описания) | concept_id, canonical_name, domain |
| `cross_relations` | Кросс-связи | source_id, target_id, predicate |

---

## 7. Общие паттерны

### Конфигурация
- **Hydra + OmegaConf** для YAML-конфигурации
- **Pydantic** для валидации (схемы в `schemas.py` каждого модуля)
- **Hydra → pydantic bridge** в `cli_base/config_loader.py`

### DI
- **dependency-injector** (DeclarativeContainer + providers.Factory)
- Каждый модуль имеет `containers.py` с wiring
- `@inject` + `Provide["component"]`

### CLI
- **Click** для всех CLI-команд
- Общий базис: `cli_base/common_commands.py` (validate, show-config)
- Каждый модуль: `python -m <module> <command>`

### LLM
- **LangChain Structured Output** с `include_raw=True` + manual JSON fallback
- **Token tracking** во всех LLM-вызовах

### Замена реализаций
- `resolve_class(dotted_path, BaseClass)` — динамическая загрузка
- Конфиг указывает класс: `class_: module.path.ConcreteClass`
- Все реализации наследуют ABC из `interfaces/`

---

## 8. Данные и потоки

### Основной поток обработки статьи

```
CSV/HTML/Markdown
  → document_parser → YAML с ID-нумерацией
  → raptor_pipeline:
      chunking → RAPTOR tree → extract links → extract keywords
      → refine keywords (2-pass) → extract relations → article summary
      → store Qdrant + Neo4j
  → concept_builder:
      article selection (BFS/DFS) → keyword description (dual-context)
      → clustering (Greedy/HDBSCAN) → concept nodes
      → expand (cosine + LLM verification) → cross-relations
  → topic_modeler:
      BERTopic → Topic nodes in Neo4j
```

### Поток поиска

```
Query
  → retrieval (multi-query generation)
  → parallel Qdrant search (chunks + concepts + relations)
  → deduplication with hit_count
  → Neo4j enrichment (CROSS_RELATED_TO)
  → ranking: score × hit_count
  → RetrievalResult
```

### Поток инструментов (AI Agent)

```
Agent (LangGraph / MCP client)
  → rag_tools (Pydantic I/O)
  → tools.py (async, asyncio.to_thread)
  → langgraph_tools.py (@tool) / mcp_server.py (FastMCP)
  → existing pipeline classes
```

---

## 9. Архитектурные инварианты (из general_architecture.md)

1. nothy хранит продуктовую истину, habr — реализацию
2. RAG — модуль, не система
3. Pipeline YAML — центральный контракт
4. Все ресурсные операции через Safe Action Gateway
5. Derived data не может быть виднее исходных (ACL inheritance)
6. Временные бизнес-процессы — Temporal, data/ML — Dagster

---

## 10. ADR (Architecture Decision Records)

Из final_architecture_overview_2026-05-04.md:

| ADR | Решение |
|-----|---------|
| ADR-001 | Pipeline YAML как центральный контракт |
| ADR-002 | Temporal для durable workflows, Dagster для data/ML |
| ADR-003 | Keycloak для identity, vault_acl для resource policy |
| ADR-004 | Derived data ACL inheritance |
| ADR-005 | Resource types beyond files |
| ADR-006 | Multi-dialog model (dialog_id, user_id, tenant_id) |
| ADR-007 | Extended actions (process, embed, share_with_agent, ...) |
| ADR-008 | Obsidian Vault Core — ports/adapters |
| ADR-009 | Event-driven module communication |
| ADR-010 | Observability и audit как first-class concern |

---

## 11. Структура директорий

```
rag/
├── raptor_pipeline/      # RAPTOR: chunking + summarization + embedding
├── concept_builder/       # Кросс-статейные концепты
├── retrieval/             # Мульти-источниковый поиск
├── topic_modeler/         # BERTopic тематическое моделирование
├── document_parser/       # HTML/MD → YAML с ID-нумерацией
├── vault_parser/          # Obsidian vault парсер + редактор
├── vault_acl/             # RBAC + grants + inline ACL
├── dagster_dsl/           # Декларативный DSL для Dagster
├── rag_tools/             # Pydantic I/O + LangGraph + MCP
├── voice_bot/             # Голосовой Telegram-бот
├── ui/                    # Next.js web-интерфейс
├── stores/                # Neo4j + Qdrant конкретные реализации
├── interfaces/            # ABC для всех компонентов
├── cli_base/              # Общий CLI-инфра
├── tests/                 # Тесты
├── temporal_guide/         # Temporal туториал
├── temporal_examples/      # Temporal примеры
├── kafka_streams_examples/ # Kafka streams примеры
├── keycloak_guide/        # Keycloak настройка
├── killbill_guide/        # Killbill туториал
├── docs/                  # Документация
├── parsed_yaml/           # Результаты document_parser
├── outputs/               # Выходные данные пайплайнов
└── conf/                  # Конфигурации (Hydra)
```
