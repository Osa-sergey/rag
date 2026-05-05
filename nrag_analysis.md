# Анализ nrag-требований → полезные подходы для AI Orchestrator

> Документ: `nrag требования.md` — 14 Capability Requirements, NFR, 30+ User Stories

---

## 1. Pluggable Pipeline + Policy Engine

**Из nrag:** CR-06 (плагинная архитектура), EP-RT-05 (policy engine), EP-DT-04 (connector SDK)

**Что берём:**

| nrag | Наша архитектура |
|------|-----------------|
| Plugin API + test-harness для модулей | `@register_pipeline` + JSON Schema → auto-тесты |
| Per-action policy (allowlist, dry-run) | **Policy layer** перед tool call: ACL + dry-run + allowlist |
| SDK для сторонних коннекторов | Шаблон модуля + интеграционный тест |

**Конкретное применение:**

```yaml
# Policy в pipeline definition:
policy:
  mode: "conservative"     # conservative | normal | auto
  allowlist:               # Только эти действия без подтверждения
    - "read_knowledge_graph"
    - "get_recommendations"
  require_approval:        # Требуют human-in-the-loop
    - "update_knowledge_graph"
    - "delete_entities"
  dry_run: true            # Сначала показать что будет сделано
```

> [!IMPORTANT]
> **Ключевой подход:** *Conservative mode* — агент по умолчанию работает с ограничениями. Только явно разрешённые действия выполняются автоматически. Всё критичное → Temporal signal (ждём approve).

---

## 2. Explainability + Traceability (сквозная)

**Из nrag:** CR-05, CR-07, NFR-EXPLAINABILITY-01/02, EP-RT-03, EP-RT-07

**Что берём:**

- **Каждый ответ агента** содержит: источники + confidence + logic chain
- **Per-query trace:** candidates → scoring → final context → LLM answer
- **Audit log:** raw → chunks → nodes → answer (полная цепочка)

**Конкретное применение:**

```python
@dataclass
class AgentResponse:
    answer: str
    sources: list[Source]          # Откуда взято (документы, узлы графа)
    confidence: float             # 0.0–1.0
    trace: ExecutionTrace         # Полный path: какие tools, какие данные
    pipeline_id: str | None       # Если запускался pipeline

@dataclass
class ExecutionTrace:
    steps: list[TraceStep]        # tool_name, input, output, duration
    retrieval_candidates: list    # Что нашли vector search
    ranking_scores: dict          # Как отранжировали
    llm_prompt: str               # Что отправили в LLM
```

> **Связь с Temporal:** каждый workflow execution уже имеет полную историю событий (event history). Temporal = built-in audit log для durable execution.

---

## 3. Self-Learning Loop

**Из nrag:** CR-14, EP-SL-01..07 (весь self-learn module)

**Что берём для Agent Orchestrator:**

```
User feedback (like/dislike)
       ↓
Signal accumulation (Kafka topic: user.feedback)
       ↓
Online ranker update (mem0 preferences + weights)
       ↓
Периодический retrain (Dagster scheduled job)
       ↓
A/B testing (feature flags)
       ↓
Rollback / kill-switch (если качество упало)
```

**Конкретные механизмы:**

| Механизм | Реализация | Компонент |
|----------|-----------|-----------|
| Feedback collection | Kafka `user.feedback` | Agent → Kafka |
| Online ranking update | mem0 weights adjustment | mem0 |
| Scheduled retrain | Dagster partitioned job | Dagster |
| A/B experiments | Feature flags + traffic split | Agent layer |
| Rollback | Model version registry | Dagster + Temporal |
| Suggested edges queue | Temporal signal (approve/reject) | Temporal |

> [!TIP]
> **EP-SL-07 (suggested edges queue)** — идеально ложится на Temporal: workflow создаёт «предложение», ждёт signal (approve/reject), потом применяет или откатывает.

---

## 4. Human-in-the-Loop через Temporal Signals

**Из nrag:** NFR-EXPLAINABILITY-03, EP-SL-07, EP-RT-05, EP-ST-08

**Паттерн:**

```python
# Temporal workflow
async def update_knowledge_with_approval(self, input):
    # 1. Автоматически извлекаем сущности
    entities = await workflow.execute_activity(extract_entities, ...)

    # 2. Формируем "предложение"
    proposal = await workflow.execute_activity(build_proposal, entities)

    # 3. Отправляем на approve (Kafka → UI → user)
    await workflow.execute_activity(notify_user_for_review, proposal)

    # 4. Ждём signal от пользователя (durable wait!)
    await workflow.wait_condition(lambda: self._decision is not None)

    # 5. Применяем или откатываем
    if self._decision.approved:
        await workflow.execute_activity(apply_to_graph, proposal)
    else:
        await workflow.execute_activity(discard_proposal, proposal)
```

**Где применяем:**
- Обновление графа знаний → approve новых сущностей
- Auto-trigger пайплайны → approve критичных действий
- Agent рекомендации → approve перед выполнением

---

## 5. Data Module — паттерны для пайплайнов

**Из nrag:** EP-DT-01..06

**Полезные паттерны для конструктора пайплайнов:**

| Паттерн | Описание | Модуль |
|---------|----------|--------|
| Initial + Incremental sync | Первая загрузка полная, далее дельты | Dagster partition |
| Retry + backoff для коннекторов | При сбое внешнего API → exponential backoff | Temporal RetryPolicy |
| Dedup по hash + semantic similarity | Не плодить дубли при reprocess | Dagster asset check |
| Connector health monitoring | `status`, `last_sync`, `errors` | Dagster sensor + Kafka |
| Unified raw format (JSON Schema) | Все коннекторы → единый формат | Pydantic → JSON Schema |
| Версионирование ingestion | Хранение версий при изменении source | Dagster versioning |

> [!TIP]
> **EP-DT-05 (dedup + versioning)** — готовый шаблон для pipeline step: hash документа → проверка в store → skip если не изменился → version bump если изменился.

---

## 6. Conservative Mode для Auto-Actions

**Из nrag:** EP-RT-05, EP-RT-08, CR-02

**Три уровня автономности пайплайнов:**

```
Level 0: Manual      — только по запросу пользователя через chat
Level 1: Notify      — auto-trigger, но результат → ожидание approve
Level 2: Auto        — полностью автоматический (только для safe actions)
```

```yaml
# В pipeline definition:
autonomy:
  level: 1  # notify
  auto_actions: ["read", "fetch", "analyze"]
  notify_actions: ["update_graph", "send_email"]
  blocked_actions: ["delete", "payment"]
```

---

## Итого: что добавить в архитектуру

| # | Из nrag | Добавляем |
|---|---------|----------|
| 1 | Policy Engine | `policy` секция в pipeline YAML (conservative mode, allowlist, dry-run) |
| 2 | Traceability | `ExecutionTrace` в каждом ответе агента |
| 3 | Self-learning | Feedback → Kafka → mem0 update → scheduled retrain |
| 4 | Suggested queue | Temporal `wait_condition` для approve/reject предложений |
| 5 | Connector patterns | Retry, dedup, versioning как стандартные pipeline steps |
| 6 | Autonomy levels | 3 уровня: manual / notify / auto |
