# steps

Реализации шагов пайплайна — каждый step это Python-модуль с явным контрактом, который подключается к dagster_dsl.

## Что такое step

Step — атомарная единица обработки в графе исполнения Dagster. Каждый step:

1. Имеет Pydantic-схему конфигурации (`*Config`)
2. Имеет Pydantic-схему выходных данных (`*Output`)
3. Запускается через CLI: `python -m steps.<step_name> --config ...`
4. Регистрируется в dagster_dsl: `@register_step("module.step_name")`
5. Передаёт данные другим шагам через типизированные выходы

## Как написать step

```python
# steps/parse_documents.py

from pydantic import BaseModel
from common.contracts.lineage import SourceRef

class ParseDocumentsConfig(BaseModel):
    input_file: str
    output_dir: str = "parsed_yaml"

class ParseDocumentsOutput(BaseModel):
    output_dir: str
    file_count: int
    files: list[str]
    source_refs: list[SourceRef] = []  # lineage

def run(config: ParseDocumentsConfig) -> ParseDocumentsOutput:
    # ... логика ...
    return ParseDocumentsOutput(
        output_dir=config.output_dir,
        file_count=len(parsed_files),
        files=parsed_files,
        source_refs=source_refs,
    )
```

Подключение в dagster_dsl:

```yaml
steps:
  parse:
    module: steps.parse_documents
    config:
      input_file: data/articles.csv
    outputs:
      output_dir: str
      file_count: int
```

## Список шагов

| Step | Назначение | Статус |
|------|-----------|--------|
| `parse_documents` | HTML/Markdown → структурированный YAML | Не начат |
| `run_raptor` | RAPTOR: chunking → GMM tree → summaries → embeddings | Не начат |
| `build_concepts` | Кросс-статейные концепты из ключевых слов | Не начат |
| `rag_search` | Мульти-источниковый поиск (chunks + concepts + relations) | Не начат |
| `train_topics` | BERTopic тематическое моделирование | Не начат |

## Связь с другими модулями

- **common** — контракты (SourceRef, DerivedArtifact, AuditEvent) и порты (PolicyDecisionPort, AuditSinkPort)
- **acl** — каждый step проверяет права на обработку данных и наследует ACL для derived artifacts
- **vault_tools** — шаги чтения/записи vault используют VaultReader с policy-check
- **dagster_dsl** — шаги регистрируются и собираются в пайплайны

## Структура

```
steps/
  __init__.py
  parse_documents.py    # HTML/CSV/MD → YAML
  run_raptor.py         # RAPTOR pipeline
  build_concepts.py     # Concept builder
  rag_search.py         # Multi-source retrieval
  train_topics.py       # BERTopic
```
