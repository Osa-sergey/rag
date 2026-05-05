# AI Agent Orchestrator — архитектура v3

## Поток: модуль → Dagster → UI → Tool → Agent

```
1. Мы пишем модуль          →  Python-модуль (парсинг, NER, граф...)
2. Модуль → Dagster step    →  @asset / @op зарегистрирован в StepRegistry
3. UI DAG Builder           →  Пользователь собирает pipeline из шагов
4. Pipeline + описание      →  Описание + JSON Schema → Tool для LLM
5. Agent вызывает tool      →  Temporal workflow → Dagster job → результат
6. Kafka auto-trigger       →  Часть пайпов запускается автоматически по событию
```

---

## Архитектура

```
┌─────────────────────────────────────────────────────────────┐
│  UI (React Flow + GraphQL Federation)                       │
│  ┌────────────┐  ┌───────────────┐  ┌─────────────────────┐│
│  │ DAG Builder │  │ Pipeline      │  │ Tool Description    ││
│  │ (собирает   │  │ Inspector     │  │ Editor              ││
│  │ шаги в пайп)│  │ (JSON Schema) │  │ (описание для LLM)  ││
│  └─────┬──────┘  └───────┬───────┘  └──────────┬──────────┘│
└────────┼─────────────────┼──────────────────────┼───────────┘
         │                 │                      │
         ▼                 ▼                      ▼
┌─────────────────────────────────────────────────────────────┐
│  Backend (GraphQL Federation)                               │
│  ┌──────────┐  ┌──────────────┐  ┌────────────────────────┐│
│  │ DAG      │  │ Tool         │  │ ACL Service            ││
│  │ Subgraph │  │ Registry     │  │ (роли, права на пайпы) ││
│  └─────┬────┘  └──────┬───────┘  └────────────────────────┘│
└────────┼──────────────┼─────────────────────────────────────┘
         │              │
    ┌────▼──────────────▼─────────────┐
    │        Kafka Event Bus          │
    │  • pipeline.trigger             │
    │  • pipeline.status / result     │
    │  • auto.trigger (auto-запуск)   │
    │  • agent.callback               │
    └──┬──────────┬──────────┬────────┘
       │          │          │
  ┌────▼───┐ ┌───▼────┐ ┌───▼──────┐
  │Temporal │ │Dagster  │ │ LLM     │
  │Workflow │ │Jobs     │ │ Agent   │
  │(durable)│ │(assets) │ │+ mem0   │
  └────────┘ └────────┘ └─────────┘
```

---

## Layer 1: Модули → Dagster Steps

Мы пишем модули с бизнес-логикой. Каждый модуль регистрируется как **Dagster step** в `StepRegistry`:

```python
# raptor_pipeline/indexer.py — модуль, который мы пишем
class ArticleIndexer:
    def run(self, articles: list[str]) -> IndexResult: ...

# В Dagster — становится asset/step
@asset(group="knowledge", tags={"module": "raptor_pipeline.indexer"})
def indexed_articles(raw_articles):
    indexer = ArticleIndexer()
    return indexer.run(raw_articles)
```

В UI видим через `StepDefinition` (GraphQL DAG Subgraph):
```graphql
type StepDefinition @key(fields: "name") {
  name: String!          # "raptor_pipeline.indexer"
  description: String
  jsonSchema: JSON       # Pydantic → JSON Schema → авто-форма
  tags: JSON!            # {"module": "raptor_pipeline", "type": "indexing"}
}
```

---

## Layer 2: UI DAG Builder → Pipeline

В **DAG Builder** (React Flow) пользователь:

1. Перетаскивает шаги из каталога на canvas
2. Соединяет входы/выходы (DataEdge с типизацией)
3. Настраивает параметры в Inspector (JSON Schema → авто-форма)
4. Добавляет callbacks (retry, alert, success/failure)
5. Сохраняет как YAML pipeline

---

## Layer 3: Pipeline → Tool для LLM (новое)

Для того чтобы pipeline стал **tool для LLM**, в UI нужно:

### Tool Description Editor (в Pipeline Inspector)

```yaml
# Добавляется к pipeline:
tool:
  enabled: true
  name: "update_knowledge_graph"
  description: |
    Парсит список статей по URL, извлекает именованные сущности (NER),
    обновляет граф знаний в Neo4j. Возвращает количество добавленных
    и обновлённых сущностей.
  parameters:
    urls:
      type: array
      items: { type: string }
      description: "Список URL статей для обработки"
    depth:
      type: integer
      default: 1
      description: "Глубина извлечения связей (1-3)"
  acl_group: "editors"
  estimated_duration: "5-30 мин"
```

### Что генерируется для LLM

```json
{
  "type": "function",
  "function": {
    "name": "update_knowledge_graph",
    "description": "Парсит список статей по URL, извлекает именованные сущности...",
    "parameters": {
      "type": "object",
      "properties": {
        "urls": {"type": "array", "items": {"type": "string"}},
        "depth": {"type": "integer", "default": 1}
      },
      "required": ["urls"]
    }
  }
}
```

> [!IMPORTANT]
> **Без описания → без tool.** Пайплайн без заполненного `tool.description` не публикуется как tool для LLM. Описание — обязательное поле.

---

## Layer 4: Auto-trigger по Kafka

Часть пайплайнов запускается **автоматически** при появлении события в Kafka:

```yaml
# В pipeline YAML:
triggers:
  - type: kafka
    topic: "articles.new"
    filter:
      source: "habr"
    pipeline_params:
      urls: "{{ event.urls }}"
      depth: 1
  - type: kafka
    topic: "schedule.daily"
    cron: "0 8 * * *"
```

### Примеры auto-trigger сценариев

| Kafka topic | Что запускается | Зачем |
|-------------|----------------|-------|
| `articles.new` | Knowledge Update Pipeline | Новая статья → автоматически в граф |
| `schedule.daily` | Recommendations Pipeline | Ежедневный анализ заметок + расписания |
| `graph.stale_detected` | Graph Refresh Pipeline | Обнаружен устаревший концепт → пересчёт |
| `user.task_completed` | Summary Pipeline | Задача закрыта → обновить отчёт |

### Kafka Consumer (Dagster Sensor / Temporal)

```python
# Dagster sensor слушает Kafka
@sensor(job=auto_pipeline_job)
def kafka_auto_trigger(context):
    for msg in kafka_consumer.poll("articles.new"):
        # Ищем pipeline с matching trigger
        pipeline = registry.find_by_trigger("articles.new")
        if pipeline and acl.check(msg.user, pipeline):
            yield RunRequest(
                run_key=msg.offset,
                run_config=pipeline.build_config(msg.data),
            )
```

---

## ACL + mem0

### ACL: проверка на каждом уровне

```
UI:     Пользователь видит только пайпы своей ACL-группы
Agent:  ACL check перед tool call
Kafka:  Auto-trigger проверяет права источника события
```

### mem0: персонализация агента

```python
# Agent загружает контекст перед каждым запросом
user_context = mem0.get(user_id)
# → preferences, history, current_project, pending_tasks
# → Агент не переспрашивает, использует контекст
```

---

## Multi-Dialog + Kafka Callbacks

```
Dialog 1: "Обнови граф знаний"
  → Kafka: pipeline.trigger {dialog_id: "d1", pipeline: "knowledge_update"}
  → Temporal workflow запускается
  → Agent: "Запустил, ≈30 мин"
  ... (пользователь может переключиться)
  ← Kafka: pipeline.result {dialog_id: "d1", result: {entities: 234}}
  → Agent: "Готово! 234 сущности"

Dialog 2 (параллельно): "Что у меня на сегодня?"
  → Direct tool calls (быстро)
  → Agent: "3 встречи, 2 PR на ревью"
```

---

## Фазы реализации

### Phase 1 — Tool Registry + Kafka
- [ ] Tool Description Editor в UI Pipeline Inspector
- [ ] Tool Registry: pipeline → tool definition
- [ ] Kafka topics: `pipeline.trigger/status/result`
- [ ] Dagster sensor для Kafka auto-trigger

### Phase 2 — Agent + ACL + mem0
- [ ] LLM Agent с tool calling из Tool Registry
- [ ] ACL: роли, проверка прав на pipeline
- [ ] mem0: хранение и загрузка контекста пользователя
- [ ] Multi-dialog с Kafka callbacks

### Phase 3 — Temporal + Advanced
- [ ] Temporal workflows для долгих пайпов
- [ ] Human-in-the-loop через signals
- [ ] Agent-to-agent delegation
- [ ] Auto-pipeline generation (LLM описывает → система создаёт pipeline)
