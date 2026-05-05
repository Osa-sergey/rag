# Kafka Streams Examples — stream processing на faust-streaming

> Набор примеров stream processing паттернов для AI Agent Orchestrator на [faust-streaming](https://github.com/faust-streaming/faust).

## Содержание

| Пример | Тема | Паттерн Kafka Streams |
|--------|------|----------------------|
| [ex01](#example-01--smart-triggers) | Smart Triggers | Windowed batching: `take(N, within=T)` |
| [ex02](#example-02--stream-enrichment) | Stream Enrichment | Stream-Table JOIN + ACL routing |
| [ex03](#example-03--anomaly-detection) | Anomaly Detection | Sliding window + error threshold |
| [ex04](#example-04--fan-in-aggregation) | Fan-In Aggregation | `group_by` + Table accumulation |
| [ex05](#example-05--habit-detection) | Habit Detection | Temporal pattern mining |
| [ex06](#example-06--feedback-loop) | Feedback Loop | Online scoring + kill-switch |

## Быстрый старт

```bash
pip install faust-streaming

# Запуск тестов (in-memory, без Kafka broker)
python -m pytest kafka_streams_examples/tests/ -v
```

> **Все тесты работают без Kafka** — через `agent.test_context()` + `store='memory://'`.

---

## Example 01 — Smart Triggers

**Файл:** `ex01_smart_triggers/definitions.py`

### Проблема
1 event → 1 pipeline run = слишком много мелких запусков.

### Решение
```python
@app.agent(articles_topic, sink=[batch_trigger_topic])
async def batch_trigger(stream):
    # Ждёт до 5 событий ИЛИ 10 минут
    async for batch in stream.take(5, within=timedelta(minutes=10)):
        urls = [a.url for a in batch]
        yield BatchTriggerEvent(urls=urls, count=len(batch))
```

---

## Example 02 — Stream Enrichment

**Файл:** `ex02_stream_enrichment/definitions.py`

### Паттерн: Stream-Table JOIN

```
event {user_id, pipeline}  ──┐
                             ├──→ enriched {user_id, role, acl_ok}
user_profiles Table ─────────┘         ↓
                                 ACL ok? → enriched_topic
                                 ACL deny? → rejected_topic
```

### Ключевой код
```python
user_profiles = app.Table("user-profiles", default=UserProfile)

@app.agent(requests_topic)
async def enrich_and_route(stream):
    async for request in stream:
        profile = user_profiles.get(request.user_id)  # O(1) lookup
        acl_ok = profile.role in PIPELINE_ACL[request.pipeline_name]
        if acl_ok:
            await enriched_topic.send(value=enriched)
        else:
            await rejected_topic.send(value=enriched)
```

---

## Example 03 — Anomaly Detection

**Файл:** `ex03_anomaly_detection/definitions.py`

### Sliding Window Logic

```
Event(error) → add timestamp → filter(last 5 min) → count > 5?
                                                      ↓ yes
                                               PAUSE pipeline
Event(success) → if paused → RESUME
```

---

## Example 04 — Fan-In Aggregation

**Файл:** `ex04_fan_in/definitions.py`

### Сценарий
Agent запускает 3 pipeline параллельно. Fan-in собирает все результаты:

```
Pipeline A ──→ result ──┐
Pipeline B ──→ result ──┼──→ AggregatedResult
Pipeline C ──→ result ──┘    {total: 3, successful: 2, failed: 1}
```

---

## Example 05 — Habit Detection

**Файл:** `ex05_habit_detection/definitions.py`

### Temporal Pattern Mining

```python
def detect_pattern(action, timestamps):
    # Частотный анализ по дням недели и часам
    day_counter = Counter(dt.weekday() for dt in dts)
    hour_counter = Counter(dt.hour for dt in dts)
    # confidence = (day_regularity + hour_regularity) / 2
    # > 0.6 → habit detected: "Mon at 9:00"
```

---

## Example 06 — Feedback Loop

**Файл:** `ex06_feedback_loop/definitions.py`

### Online Scoring + Kill-Switch

```
feedback (+1/-1) → score update → check thresholds
                                    ↓
                    score < -5 → KILL (disable pipeline)
                    score < -2 → WARN
                    was killed, score > -5 → RECOVERED
```

---

## Kafka Streams vs обычный Consumer

| Обычный Consumer | Kafka Streams (Faust) |
|-----------------|----------------------|
| 1 event → 1 action | Windowed: N events → 1 action |
| Stateless | **Stateful**: Table (KTable) |
| Нет join | **Stream-Table JOIN** |
| Нет агрегации | **Windowed aggregation** |
| Push only | **group_by** + routing |

## Ссылки

- [Faust-streaming](https://github.com/faust-streaming/faust)
- [Kafka Streams Concepts](https://docs.confluent.io/platform/current/streams/concepts.html)
- [Faust Documentation](https://faust-streaming.github.io/faust/)
