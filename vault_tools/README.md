# vault_tools

Модуль для работы с Obsidian Vault — чтение, парсинг, редактирование заметок.

## Назначение

Единственный модуль, который напрямую работает с файловой системой Obsidian Vault. Все остальные модули обращаются к vault только через vault_tools.

## Что делает

- **Inventory** — сканирование vault, реестр файлов с метаданными
- **Парсинг** — разбор markdown: frontmatter, теги, wiki-links, заголовки, задачи, блоки
- **Чтение** — получение контента файла целиком или по блокам (с учётом ACL)
- **Редактирование** — CRUD задач, добавление frontmatter, обновление контента
- **Извлечение** — данные сна/энергии из daily notes, реестр людей, рекуррентные задачи

## Что НЕ делает

- Не решает вопросы авторизации — делегирует acl через PolicyDecisionPort
- Не хранит векторные представления — это stores
- Не строит граф концептов — это concept_builder
- Не управляет пайплайнами — это dagster_dsl

## Модели

### VaultFile

```python
class VaultFile(BaseModel):
    file_id: str              # стабильный ID (на основе пути)
    vault_id: str
    path: str                 # относительный путь от корня vault
    title: str | None = None
    tags: list[str] = []
    frontmatter: dict = {}
    wiki_links: list[str] = []    # [[other-note]]
    headings: list[str] = []
    word_count: int = 0
    content_hash: str | None = None
    owner_id: str | None = None
    visibility: str = "private"
    acl_labels: list[str] = []
    updated_at: datetime | None = None
```

### VaultBlock

```python
class VaultBlock(BaseModel):
    block_id: str             # стабильный ID блока (file_id + heading path)
    file_id: str
    vault_id: str
    heading_path: str         # "Заголовок > Подзаголовок"
    level: int                # уровень заголовка (1-6)
    content: str
    content_hash: str | None = None
    tags: list[str] = []
    wiki_links: list[str] = []
    start_line: int
    end_line: int
```

### VaultTask

```python
class VaultTask(BaseModel):
    task_id: str
    file_id: str
    status: Literal["todo", "in_progress", "done", "cancelled"]
    text: str
    priority: str | None = None         # 🔴 🟡 🟢
    scheduled: date | None = None
    due: date | None = None
    completion: date | None = None
    recurrence: str | None = None        # 🔁 every day
    people: list[str] = []               # @person
    wiki_links: list[str] = []           # [[note]]
    tags: list[str] = []
    time_slot: str | None = None
    line_number: int
```

### SleepData / EnergyData

```python
class SleepData(BaseModel):
    date: date
    bedtime: time | None = None
    wake_time: time | None = None
    duration_hours: float | None = None
    quality: int | None = None          # 1-5
    # ... 14 полей

class EnergyData(BaseModel):
    date: date
    morning: int | None = None          # 1-5
    afternoon: int | None = None
    evening: int | None = None
    overall: int | None = None
```

## Компоненты

| Компонент | Назначение |
|-----------|-----------|
| `VaultScanner` | Инвентаризация vault — список файлов с метаданными |
| `VaultParser` | Парсинг markdown → VaultFile, VaultBlock[], VaultTask[] |
| `VaultReader` | Чтение файла/блока с проверкой ACL через PolicyDecisionPort |
| `DailyNoteEditor` | CRUD задач, сон/энергия/фокус в daily notes |
| `PeopleRegistry` | Реестр людей из vault/people/ — fuzzy matching, группы |
| `LinkResolver` | Разрешение wiki-links и обратных ссылок |

## Связь с acl

VaultReader **не отдаёт** контент файла без проверки:

```python
class VaultReader:
    def __init__(self, policy_port: PolicyDecisionPort, ...): ...

    def read_file(self, principal: PrincipalContext, path: str, purpose: str) -> VaultFile:
        decision = self.policy_port.check(principal, path, "read", purpose)
        if not decision.allowed:
            raise AccessDeniedError(decision.reason)
        # ... читать и вернуть

    def read_blocks(self, principal: PrincipalContext, path: str, purpose: str) -> list[VaultBlock]:
        # Проверка ACL, фильтрация блоков по visibility
```

## Связь с common

- Использует `PrincipalContext` из `common.contracts.identity`
- Использует `PolicyDecisionPort` из `common.ports.policy_decision`
- Возвращает `SourceRef` из `common.contracts.lineage` (для lineage-трекинга)
- Генерирует `AuditEvent` через `AuditSinkPort`

## Структура

```
vault_tools/
  __init__.py
  models.py            # VaultFile, VaultBlock, VaultTask, SleepData, EnergyData
  scanner.py           # VaultScanner — инвентаризация
  parser.py            # VaultParser — разбор markdown
  reader.py            # VaultReader — чтение с ACL
  editor.py            # DailyNoteEditor — CRUD задач и daily notes
  people.py            # PeopleRegistry — реестр людей
  links.py             # LinkResolver — wiki-links и обратные ссылки
```
