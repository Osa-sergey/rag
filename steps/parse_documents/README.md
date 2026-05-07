# parse_documents

**HTML/Markdown → structured YAML** с иерархическими блочными ID.

Модуль преобразует документы (CSV с HTML-колонкой или Markdown-файлы) в структурированные YAML-файлы, где каждый блок имеет точечный ID (например `1`, `1.2`, `1.2.3`). Дополнительно извлекает изображения и ссылки в отдельные YAML-файлы.

## Структура модуля

```
steps/parse_documents/
├── __init__.py          # Публичный API модуля
├── __main__.py          # CLI入口 (Click + Hydra)
├── interfaces.py        # ABC: BaseStructurizer, BaseTextRenderer
├── schemas.py           # Pydantic-схемы: ParseDocumentsConfig, ParseDocumentsOutput
├── containers.py        # DI-контейнер (dependency_injector)
├── conf/                # Hydra-конфигурация
│   ├── config.yaml      # Мастер-конфиг с defaults
│   ├── structurizer/    # Config group: адаптеры структуризатора
│   │   └── article.yaml
│   └── text_renderer/   # Config group: адаптеры рендерера
│       └── markdown.yaml
└── src/
    ├── pipeline.py      # Оркестрация: run(), extract_text_from_file(), …
    ├── links_extractor.py  # Извлечение images/links из YAML
    └── impl/
        ├── structurizer.py   # ArticleStructurizer (HTML/MD → блоки)
        └── text_renderer.py  # MarkdownTextRenderer (блоки → Markdown)
```

## Архитектура

```
                    ┌──────────────┐
  CSV / Markdown ──▶│  Structurizer│──▶ structured YAML (блоки с ID)
                    └──────────────┘
                           │
                    ┌──────▼──────┐
                    │TextRenderer │──▶ Markdown text (по ID-диапазону)
                    └─────────────┘
                           │
                    ┌──────▼──────┐
                    │LinksExtractor│──▶ images.yaml + links.yaml
                    └─────────────┘
```

### Adapter Pattern

`Structurizer` и `TextRenderer` — это интерфейсы (`BaseStructurizer`, `BaseTextRenderer`), реализация которых определяется через конфиг:

- **Hydra config groups** — `conf/structurizer/` и `conf/text_renderer/`
- **DI-контейнер** — `ParseDocumentsContainer` разрешает реализацию через `_class_`
- **CLI override** — `structurizer=my_custom` переключает адаптер

Чтобы добавить новую реализацию:
1. Создать класс, наследующий `BaseStructurizer` или `BaseTextRenderer`
2. Создать `conf/structurizer/my_custom.yaml` с `_class_: my.module.MyStructurizer`
3. Запустить: `python -m steps.parse_documents run -o structurizer=my_custom`

## Программный вызов (без CLI)

Все функции доступны как обычные Python-функции — для Dagster, Airflow и других оркестраторов:

```python
from steps.parse_documents.src.pipeline import (
    run,
    extract_text_from_file,
    extract_assets_from_file,
    list_all_ids_from_file,
    check_ids_in_file,
)
from steps.parse_documents.schemas import ParseDocumentsConfig
from common.config import load_config

# Вариант 1: С конфигом из YAML (тот же что использует CLI)
cfg = load_config("steps/parse_documents/conf", "config", ParseDocumentsConfig,
                  overrides=("input_file=README.md",))
result = run(cfg)

# Вариант 2: Конфиг напрямую
cfg = ParseDocumentsConfig(input_file="README.md", input_format="md")
result = run(cfg)

# Утилиты — без конфига (подтянется дефолтный)
text = extract_text_from_file("parsed_yaml/article.yaml", start_id="1.2", end_id="1.4")
ids = list_all_ids_from_file("parsed_yaml/article.yaml")
ok = check_ids_in_file("parsed_yaml/article.yaml")
img, lnk = extract_assets_from_file("parsed_yaml/article.yaml", "assets")
```

## Документация

- **[CONFIG.md](CONFIG.md)** — полное описание параметров конфигурации и CLI-команд с примерами