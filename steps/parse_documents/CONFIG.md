# Конфигурация parse_documents

Полное описание параметров конфигурации, Hydra config groups и всех CLI-команд с примерами.

---

## Параметры конфигурации

### Глобальные параметры (`ParseDocumentsConfig`)

| Параметр | Тип | По умолчанию | Описание |
|----------|-----|-------------|----------|
| `input_file` | `str \| null` | `null` | Путь к входному файлу (CSV или Markdown). Обязателен для команды `run`. |
| `input_format` | `auto \| csv \| md` | `auto` | Формат входа. `auto` — определяется по расширению файла (`.csv` → csv, `.md` → md). |
| `output_dir` | `str` | `parsed_yaml` | Директория для выходных YAML-файлов с результатами парсинга. |
| `html_column` | `str` | `content_html` | Имя колонки с HTML-контентом в CSV (только для `input_format=csv`). |
| `assets_dir` | `str` | `assets` | Директория для извлечённых images/links YAML-файлов. |
| `log_level` | `str` | `INFO` | Уровень логирования (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |
| `log_file` | `str \| null` | `null` | Путь к файлу логов JSON. `null` — только консоль. |

### Adapter-параметры

| Параметр | Тип | Описание |
|----------|-----|----------|
| `structurizer._class_` | `str` | Dotted path к классу-реализации `BaseStructurizer` |
| `text_renderer._class_` | `str` | Dotted path к классу-реализации `BaseTextRenderer` |

---

## Hydra Config Groups

Конфигурация адаптеров вынесена в отдельные YAML-файлы (config groups):

```
conf/
├── config.yaml                  # Мастер-конфиг
├── structurizer/
│   └── article.yaml             # ArticleStructurizer (default)
└── text_renderer/
    └── markdown.yaml            # MarkdownTextRenderer (default)
```

### Мастер-конфиг (`conf/config.yaml`)

```yaml
defaults:
  - structurizer@structurizer: article    # → conf/structurizer/article.yaml
  - text_renderer@text_renderer: markdown # → conf/text_renderer/markdown.yaml
  - _self_

input_file: null
input_format: auto
output_dir: parsed_yaml
html_column: content_html
assets_dir: assets
log_level: INFO
```

Синтаксис `structurizer@structurizer: article` означает: загрузить `conf/structurizer/article.yaml` и поместить его содержимое в ключ `structurizer` итогового конфига.

### Добавление нового адаптера

1. Создать `conf/structurizer/my_custom.yaml`:
   ```yaml
   _class_: my.module.CustomStructurizer
   # ... дополнительные параметры адаптера
   ```

2. Запустить с переключением:
   ```bash
   python -m steps.parse_documents run -o structurizer=my_custom
   ```

---

## CLI-команды

Запуск: `uv run python -m steps.parse_documents <command> [options]`

Глобальные опции:
- `-v, --verbose` — включить DEBUG-логирование

---

### `run` — Парсинг документов

Основная команда. Преобразует CSV/Markdown в структурированные YAML-файлы с блочными ID.

**Опции:**
| Опция | Описание |
|-------|----------|
| `-o, --override TEXT` | Hydra override (`key=value`). Можно указывать несколько раз. |

**Примеры:**

```bash
# Парсинг Markdown-файла
uv run python -m steps.parse_documents run -o input_file=README.md

# Парсинг CSV с HTML-колонкой
uv run python -m steps.parse_documents run -o input_file=data/articles.csv

# Явное указание формата
uv run python -m steps.parse_documents run -o input_file=data/articles.csv -o input_format=csv

# Кастомная выходная директория
uv run python -m steps.parse_documents run -o input_file=README.md -o output_dir=output/parsed

# Кастомная колонка HTML в CSV
uv run python -m steps.parse_documents run -o input_file=data.csv -o html_column=body_html

# С переключением адаптера structurizer
uv run python -m steps.parse_documents run -o input_file=README.md -o structurizer=my_custom

# Несколько overrides сразу
uv run python -m steps.parse_documents run \
  -o input_file=README.md \
  -o output_dir=output/parsed \
  -o assets_dir=output/assets \
  -o log_level=DEBUG

# Verbose-режим (DEBUG логирование)
uv run python -m steps.parse_documents -v run -o input_file=README.md
```

**Выходной формат (JSON):**
```json
{
  "step_name": "parse_documents",
  "status": "ok",
  "duration_sec": 0.03,
  "output_dir": "parsed_yaml",
  "file_count": 1,
  "files": ["parsed_yaml/README_20260506_134500.yaml"],
  "assets_dir": "assets",
  "images_count": 0,
  "links_count": 3
}
```

---

### `show-config` — Показать конфигурацию

Показывает резолвленный конфиг в YAML-формате (после применения всех defaults и overrides).

**Опции:**
| Опция | Описание |
|-------|----------|
| `-o, --override TEXT` | Hydra override (`key=value`). |

**Примеры:**

```bash
# Дефолтный конфиг
uv run python -m steps.parse_documents show-config

# Конфиг с overrides
uv run python -m steps.parse_documents show-config -o input_file=README.md -o log_level=DEBUG

# Проверить какой адаптер будет использован
uv run python -m steps.parse_documents show-config -o structurizer=my_custom
```

**Пример вывода:**
```yaml
structurizer:
  _class_: steps.parse_documents.src.impl.structurizer.ArticleStructurizer
text_renderer:
  _class_: steps.parse_documents.src.impl.text_renderer.MarkdownTextRenderer
input_file: null
input_format: auto
output_dir: parsed_yaml
html_column: content_html
assets_dir: assets
log_level: INFO
```

---

### `validate` — Валидация конфигурации

Проверяет, что конфигурация валидна (Hydra + Pydantic). Не запускает парсинг.

**Опции:**
| Опция | Описание |
|-------|----------|
| `-o, --override TEXT` | Hydra override (`key=value`). |

**Примеры:**

```bash
# Валидация дефолтного конфига
uv run python -m steps.parse_documents validate

# Валидация с overrides
uv run python -m steps.parse_documents validate -o input_file=README.md -o output_dir=/tmp/out
```

---

### `extract-text` — Извлечение текста по ID-диапазону

Извлекает Markdown-текст из уже распарсенного YAML-файла по диапазону блочных ID.

**Опции:**
| Опция | Описание |
|-------|----------|
| `-f, --file TEXT` | Путь к YAML-файлу с результатами парсинга. **Обязателен.** |
| `-s, --start-id TEXT` | Начальный ID блока. **Обязателен.** |
| `-e, --end-id TEXT` | Конечный ID блока (включительно). Если не указан — до конца. |

**Примеры:**

```bash
# Извлечь текст начиная с блока 1.2
uv run python -m steps.parse_documents extract-text \
  -f parsed_yaml/README_20260506_134500.yaml \
  -s 1.2

# Извлечь текст с блока 1.2 по 1.4 (включительно)
uv run python -m steps.parse_documents extract-text \
  -f parsed_yaml/README_20260506_134500.yaml \
  -s 1.2 -e 1.4

# Извлечь текст конкретного блока
uv run python -m steps.parse_documents extract-text \
  -f parsed_yaml/README_20260506_134500.yaml \
  -s 1.2.1 -e 1.2.1

# Извлечь весь документ начиная с блока 1
uv run python -m steps.parse_documents extract-text \
  -f parsed_yaml/README_20260506_134500.yaml \
  -s 1
```

---

### `extract-assets` — Извлечение изображений и ссылок

Извлекает изображения и ссылки из распарсенного YAML в отдельные файлы.

**Опции:**
| Опция | Описание |
|-------|----------|
| `-f, --file TEXT` | Путь к YAML-файлу с результатами парсинга. **Обязателен.** |
| `-o, --output-dir TEXT` | Директория для images/links YAML. По умолчанию: `assets`. |

**Примеры:**

```bash
# Извлечь в директорию по умолчанию (assets/)
uv run python -m steps.parse_documents extract-assets \
  -f parsed_yaml/README_20260506_134500.yaml

# Извлечь в кастомную директорию
uv run python -m steps.parse_documents extract-assets \
  -f parsed_yaml/README_20260506_134500.yaml \
  -o output/assets
```

**Выходные файлы:**
- `<output_dir>/<article_id>_images.yaml` — список изображений
- `<output_dir>/<article_id>_links.yaml` — список ссылок

---

### `list-ids` — Список всех блочных ID

Выводит все блочные ID из распарсенного YAML-файла (по одному на строку).

**Опции:**
| Опция | Описание |
|-------|----------|
| `-f, --file TEXT` | Путь к YAML-файлу с результатами парсинга. **Обязателен.** |

**Примеры:**

```bash
# Список всех ID
uv run python -m steps.parse_documents list-ids \
  -f parsed_yaml/README_20260506_134500.yaml

# Подсчёт количества блоков
uv run python -m steps.parse_documents list-ids \
  -f parsed_yaml/README_20260506_134500.yaml | wc -l
```

**Пример вывода:**
```
1
1.1
1.2
1.2.1
1.2.2
1.2.2.1
...
```

---

### `check-ids` — Проверка последовательности ID

Проверяет, что блочные ID образуют последовательную нумерацию без пропусков. Выходит с кодом 0 если OK, с кодом 1 если есть пропуски.

**Опции:**
| Опция | Описание |
|-------|----------|
| `-f, --file TEXT` | Путь к YAML-файлу с результатами парсинга. **Обязателен.** |

**Примеры:**

```bash
# Проверка ID
uv run python -m steps.parse_documents check-ids \
  -f parsed_yaml/README_20260506_134500.yaml

# Использование в скриптах (exit code)
uv run python -m steps.parse_documents check-ids \
  -f parsed_yaml/README_20260506_134500.yaml && echo "OK" || echo "FAIL"
```

**Вывод при успехе:**
```
OK — IDs are sequential
```

**Вывод при ошибке:**
```
FAIL — ID gaps detected
```

---

## Типичный workflow

```bash
# 1. Парсинг документа
uv run python -m steps.parse_documents run -o input_file=README.md

# 2. Проверка что ID последовательны
uv run python -m steps.parse_documents check-ids \
  -f parsed_yaml/README_20260506_134500.yaml

# 3. Просмотр всех ID
uv run python -m steps.parse_documents list-ids \
  -f parsed_yaml/README_20260506_134500.yaml

# 4. Извлечение текста нужного фрагмента
uv run python -m steps.parse_documents extract-text \
  -f parsed_yaml/README_20260506_134500.yaml \
  -s 1.2 -e 1.4

# 5. Извлечение изображений и ссылок
uv run python -m steps.parse_documents extract-assets \
  -f parsed_yaml/README_20260506_134500.yaml
```
