# common

Общий модуль: контракты, интерфейсы, инфраструктура конфигурации и базовые абстракции шагов. Всё, что нужно для создания нового step — здесь.

## Состав

| Сабмодуль | Назначение | Статус |
|-----------|-----------|--------|
| `config/` | Hydra + OmegaConf → Pydantic bridge, class resolver, утилиты | реализовано |
| `step/` | Базовые модели StepConfig / StepOutput, CLI-генератор, DI-хелпер | реализовано |
| `interfaces/` | Общие ABC (BaseGraphStore, BaseVectorStore, BaseEmbeddingProvider, BaseLLMProvider) | реализовано |
| `logging/` | structlog + Rich консоль, JSON файлы, get_logger(), визуальные хелперы | реализовано |
| `contracts/` | Доменные модели (PrincipalContext, PolicyDecision, SourceRef, AuditEvent) | спецификация |
| `ports/` | Порты внешних подсистем (IdentityProvider, PolicyDecision, Audit, Lineage, Vault, Events) | спецификация |

---

## Анатомия Step

Каждый step — самостоятельный Python-модуль, который можно запустить через CLI, подключить к dagster_dsl или вызвать из агента. Step состоит из **6 обязательных слоёв**:

```
┌─────────────────────────────────────────────────┐
│ 1. YAML Config           (conf/config.yaml)    │
│    Дефолтные значения, Hydra compose           │
├─────────────────────────────────────────────────┤
│ 2. Pydantic Schema       (schemas.py)           │
│    StepConfig + StepOutput — валидация          │
├─────────────────────────────────────────────────┤
│ 3. Interfaces             (interfaces.py)        │
│    Локальные ABC для компонентов шага           │
├─────────────────────────────────────────────────┤
│ 4. DI Container          (containers.py)         │
│    DeclarativeContainer + фабрики common.impl    │
├─────────────────────────────────────────────────┤
│ 5. Business Logic        (pipeline.py / ...)     │
│    Реализация шага, зависит от интерфейсов       │
├─────────────────────────────────────────────────┤
│ 6. CLI Entry Point       (__main__.py)           │
│    Click group + step_command() + @inject        │
└─────────────────────────────────────────────────┘
```

### Полный путь от запуска до результата

```
$ python -m steps.run_raptor run -o "chunker.max_tokens=512"
         │
         ▼
    Click CLI (__main__.py)
    ┌─ собирает опции: --override, --verbose
    └─ вызывает step_command("run_raptor", RaptorConfig, RaptorOutput, run)
         │
         ▼
    Hydra Compose (common/config/)
    ┌─ загружает steps/run_raptor/conf/config.yaml
    ├─ применяет overrides: chunker.max_tokens=512
    └─ OmegaConf.to_container() → raw dict
         │
         ▼
    Pydantic Validate (common/config/)
    ┌─ RaptorConfig.model_validate(raw)
    ├─ type coercion, field validators
    └─ ошибка → click.ClickException с понятным текстом
         │
         ▼
    DI Container (containers.py)
    ┌─ RaptorContainer(config=validated_cfg)
    ├─ create_embedding_provider(cfg.embeddings) → HuggingFaceEmbeddingProvider
    ├─ create_graph_store(cfg.graph) → Neo4jGraphStore
    ├─ create_llm(cfg.llm) → OllamaLLMProvider
    ├─ создает providers.Factory / Singleton / Resource
    └─ container.wire(modules=[__main__])
         │
         ▼
    Business Logic (pipeline.py)
    ┌─ @inject def run(cfg, pipeline=Provide["pipeline"])
    ├─ pipeline.process_file(...)
    └─ все зависимости через интерфейсы, не конкретные классы
         │
         ▼
    StepOutput
    ┌─ RaptorOutput(chunks_count=42, concepts_count=15, ...)
    └─ JSON в stdout
```

---

## 1. YAML Config

Каждый step имеет директорию `conf/` с `config.yaml` — дефолтные значения, которые Hydra подгружает при старте.

```yaml
# steps/run_raptor/conf/config.yaml
defaults:
  - _self_

input_file: null
output_dir: outputs/raptor

llm:
  provider: ollama            # → OllamaLLMConfig
  model_name: deepseek-r1:7b
  temperature: 0.3

embeddings:
  provider: huggingface       # → HuggingFaceEmbeddingConfig
  model_name: sentence-transformers/all-MiniLM-L6-v2
  embedding_dim: 384

graph:
  uri: bolt://localhost:7687   # → Neo4jGraphConfig (default)

vectors:
  host: localhost             # → QdrantVectorConfig (default)
  port: 6333

log_level: INFO
```

Переопределение через CLI: `python -m steps.run_raptor run -o "llm.temperature=0.7"`

---

## 2. Pydantic Schema

### 2.1. Config & Output модели

Каждый step определяет две модели — **Config** и **Output**:

```python
# steps/run_raptor/schemas.py
from pydantic import BaseModel, Field
from common.step import StepConfig, StepOutput
from common.impl import LLMConfig, EmbeddingConfig, GraphConfig, VectorConfig

class RaptorConfig(StepConfig):
    """Config наследует log_level и log_file от StepConfig."""
    input_file: str | None = None
    output_dir: str = "outputs/raptor"
    max_tree_levels: int = Field(3, ge=1, le=10)

    llm: LLMConfig
    embeddings: EmbeddingConfig
    graph: GraphConfig
    vectors: VectorConfig

class RaptorOutput(StepOutput):
    """Output наследует step_name, status, duration_sec от StepOutput."""
    chunks_count: int = 0
    concepts_count: int = 0
    articles_processed: int = 0
```

Поля `llm`, `embeddings`, `graph`, `vectors` — это discriminated union типы из `common/impl`.
См. [2.3](#23-механизм-разрешения-адаптеров).

### 2.2. Конфиги адаптеров

Каждый адаптер (graph store, vector store, embedding provider, LLM provider)
содержит Pydantic-модель конфига **в том же файле**, рядом с классом адаптера.

#### Правила наименования

| Адаптер | Конфиг | Файл |
|---------|--------|------|
| `Neo4jGraphStore` | `Neo4jGraphConfig` | `common/impl/graph/neo4j_store.py` |
| `QdrantVectorStore` | `QdrantVectorConfig` | `common/impl/vectors/qdrant_store.py` |
| `HuggingFaceEmbeddingProvider` | `HuggingFaceEmbeddingConfig` | `common/impl/embeddings/huggingface.py` |
| `OllamaEmbeddingProvider` | `OllamaEmbeddingConfig` | `common/impl/embeddings/ollama.py` |
| `OpenAICompatEmbeddingProvider` | `OpenAICompatEmbeddingConfig` | `common/impl/embeddings/openai_compat.py` |
| `OpenAICompatLLMProvider` | `OpenAICompatLLMConfig` | `common/impl/llm/openai_compat.py` |
| `OllamaLLMProvider` | `OllamaLLMConfig` | `common/impl/llm/ollama.py` |

**Паттерн:** `<AdapterName>Config` — имя конфига = имя адаптера + суффикс `Config`.

Каждый адаптер обязан объявлять атрибут `ConfigClass`, указывающий на его конфиг:

```python
class OllamaLLMProvider(BaseLLMProvider):
    ConfigClass = OllamaLLMConfig  # ← обязательно

    def __init__(self, cfg: OllamaLLMConfig) -> None:
        ...
```

Если `ConfigClass` отсутствует → `TypeError` при валидации конфига.

#### Базовый класс `_AdapterConfig`

Все конфиг-модели наследуют `_AdapterConfig` из `common/impl/_base.py`, который содержит общую механику:

```python
class _AdapterConfig(BaseModel):
    class_: str | None = Field(None, alias="_class_",
        description="Dotted path for dynamic class resolution")

    _adapter_dotted: ClassVar[str] = ""   # dotted path до класса адаптера
    _base_class: ClassVar[type] = None    # ABC для issubclass проверки

    model_config = {"extra": "allow", "populate_by_name": True}

    @model_validator(mode="after")
    def _validate_adapter(self):
        if self._adapter_dotted and self._base_class:
            resolve_class(self._adapter_dotted, self._base_class)
        return self
```

Конкретный конфиг объявляет только `ClassVar`-атрибуты и свои поля:

```python
class OpenAICompatLLMConfig(_AdapterConfig):
    _adapter_dotted = "common.impl.llm.openai_compat.OpenAICompatLLMProvider"
    _base_class = BaseLLMProvider

    provider: str = "openai_compat"
    model_name: str = "gpt-4o"
    # ... остальные поля ...
```

- `ClassVar` исключаются из Pydantic-схемы — не попадают в JSON/YAML
- `class_` (алиас `_class_`) — для `class_`-пути. В YAML пишется как `_class_`, в Python — `class_`
- `provider` — дискриминатор для выбора конфиг-модели в discriminated union.
  У каждого адаптера свой дефолт: `"neo4j"`, `"qdrant"`, `"huggingface"`, `"ollama"`, `"openai_compat"`
- `extra="allow"` — поля, не описанные в модели, не вызывают ошибку (forward compatibility)
- `populate_by_name=True` — разрешает и `class_`, и `_class_`

### 2.3. Механизм разрешения адаптеров

Конфиг-секция (например, `llm:`) разбирается одним из двух способов.
Оба пути гарантируют **две независимые проверки**: валидность схемы **и** принадлежность классу интерфейса.

#### Путь A: `provider` → discriminated union (стандартные провайдеры)

YAML содержит поле `provider`, по которому Pydantic выбирает нужную конфиг-модель:

```yaml
llm:
  provider: ollama           # → OllamaLLMConfig
  model_name: deepseek-r1:7b
```

```yaml
llm:
  provider: openai_compat    # → OpenAICompatLLMConfig
  model_name: gpt-4o
  api_key: sk-...
```

Механика:
1. Дискриминатор читает `provider` → маршрутизирует валидацию в конкретную конфиг-модель
2. Pydantic валидирует поля, типы, constraints — **первая проверка** (схема)
3. `_AdapterConfig._validate_adapter()` вызывает `resolve_class(_adapter_dotted, _base_class)` → `issubclass` — **вторая проверка** (тип)

Каждый стандартный конфиг наследует `_AdapterConfig`, чей `model_validator(mode="after")` вызывает `resolve_class()` с `_adapter_dotted` / `_base_class`. Если класс не наследует ABC → `TypeError` при `model_validate()`, **до** фабрики.

#### Путь B: `class_` → `_Custom*Config` (кастомные адаптеры)

YAML содержит `_class_` с dotted path до кастомного адаптера:

```yaml
llm:
  _class_: my_package.my_llm.MyLLMProvider
  custom_param: value
```

Механика — `model_validator(mode="before")` в `_CustomLLMConfig` выполняет **обе проверки при валидации**:

1. **`resolve_class(class_path, BaseLLMProvider)`** — импортирует класс + проверяет `issubclass(resolved, BaseLLMProvider)`. Если класс не наследует ABC → `TypeError`. Это гарантирует, что кастомный адаптер реализует все методы интерфейса, даже если схема конфига случайно совпала.
2. **`adapter_cls.ConfigClass`** — достаёт конфиг-класс. Если `ConfigClass` не объявлен → `TypeError`. Это гарантирует, что адаптер явно описал свою схему.
3. **`ConfigClass.model_validate(raw)`** — валидирует данные против реальной схемы адаптера. Проверяются типы полей, constraints, дефолты. Т.к. `ConfigClass` наследует `_AdapterConfig`, его `_validate_adapter()` также проверяет `issubclass`.

После `model_validator` поле `StepConfig.llm` содержит уже **провалидированный конкретный конфиг** — `_CustomLLMConfig` заменяется на `MyLLMConfig`.

Фабрика для `class_`-пути вызывает `resolve_class()` ещё раз для получения класса-адаптера (это дешёвая операция — `importlib` кэширует импорты).

#### Два вида гарантий

| Проверка | Что гарантирует | Путь A | Путь B |
|----------|----------------|--------|--------|
| `model_validate` | Схема конфига корректна (типы, constraints) | Pydantic discriminated union | `ConfigClass.model_validate()` в `model_validator(mode="before")` |
| `issubclass` | Адаптер реализует все методы ABC | `resolve_class()` в `_AdapterConfig._validate_adapter()` | `resolve_class()` в `_Custom*Config._resolve_and_validate()` + `_AdapterConfig._validate_adapter()` в resolved конфиге |

Обе проверки **независимы**: корректная схема не означает, что класс наследует нужный интерфейс,
а `issubclass` не гарантирует, что параметры конфига валидны.

### 2.4. Когда происходит валидация

**Вся валидация — при `load_config()` / `StepConfig.model_validate()`.**

Обе проверки (схема + `issubclass`) выполняются во время `model_validate()`, до вызова фабрики. Фабрики (`create_llm`, `create_graph_store`, ...) только создают объекты:

```python
def create_llm(cfg) -> BaseLLMProvider:
    cls = _get_adapter_class(cfg, _PROVIDER_LLM_MAP, BaseLLMProvider)
    return cls(cfg)           # просто instantiate, без повторной валидации
```

Это гарантирует, что ошибка в конфиге или несоответствие интерфейсу ловится **до** запуска бизнес-логики шага.

### 2.5. Как создать свой адаптер

#### Шаг 1: Реализовать класс

Создайте файл с адаптером и конфигом рядом. Адаптер наследует нужный ABC из `common.interfaces`:

```python
# my_package/my_llm.py
from pydantic import Field
from common.impl._base import _AdapterConfig
from common.interfaces.llm import BaseLLMProvider

class MyLLMConfig(_AdapterConfig):
    _adapter_dotted = "my_package.my_llm.MyLLMProvider"
    _base_class = BaseLLMProvider

    provider: str = "my_llm"       # уникальное значение для дискриминатора
    model_name: str = "my-model"
    api_url: str = "http://localhost:8080"
    temperature: float = 0.5


class MyLLMProvider(BaseLLMProvider):
    ConfigClass = MyLLMConfig      # ← обязательно, без этого TypeError

    def __init__(self, cfg: MyLLMConfig) -> None:
        self._model_name = cfg.model_name
        self._api_url = cfg.api_url
        ...

    def invoke(self, messages, **kwargs):
        ...

    async def ainvoke(self, messages, **kwargs):
        ...

    @property
    def model_name(self) -> str:
        return self._model_name
```

**Обязательные требования:**
- Класс наследует `BaseLLMProvider` (или другой ABC из `common.interfaces`)
- Объявлен `ConfigClass = <ConfigClassName>`
- Конфиг наследует `_AdapterConfig` и задаёт `_adapter_dotted` + `_base_class`
- Конфиг имеет поле `provider`
- Реализованы все `@abstractmethod` базового класса

#### Шаг 2: Подключить через YAML

Без изменения кода — просто указать `_class_`:

```yaml
llm:
  _class_: my_package.my_llm.MyLLMProvider
  model_name: my-model
  api_url: http://localhost:8080
```

#### Шаг 3 (опционально): Добавить в стандартные провайдеры

Если адаптер должен быть доступен через `provider:` без указания `_class_`,
нужно зарегистрировать его в `common/impl/__init__.py`:

1. **Импортировать конфиг и класс адаптера** (для discriminated union и provider map):
```python
from my_package.my_llm import MyLLMConfig, MyLLMProvider
```

2. **Добавить в union-тип**:
```python
LLMConfig = Annotated[
    Union[
        OpenAICompatLLMConfig,
        OllamaLLMConfig,
        MyLLMConfig,           # ← добавить перед _CustomLLMConfig
        _CustomLLMConfig,
    ],
    Discriminator(_llm_discriminator),
]
```

3. **Добавить в provider map** (прямая ссылка на класс, не dotted path):
```python
_PROVIDER_LLM_MAP = {
    "openai_compat": OpenAICompatLLMProvider,
    "ollama": OllamaLLMProvider,
    "my_llm": MyLLMProvider,     # ← добавить
}
```

После этого можно использовать:
```yaml
llm:
  provider: my_llm            # вместо _class_
  model_name: my-model
```

> **Когда добавлять в стандартные, а когда через `_class_`?**
> Если адаптер живёт в стороннем пакете или используется в одном проекте — `_class_` достаточно.
> Если адаптер добавляется в репозиторий как встроенный — регистрируйте через `provider`.

---

## 3. Interfaces

**Два вида интерфейсов:**

### Общие (в `common/interfaces/`)

Используются несколькими шагами. Определены централизованно:

```python
# common/interfaces/__init__.py
from common.interfaces.stores import BaseGraphStore
from common.interfaces.vectors import BaseVectorStore
from common.interfaces.embeddings import BaseEmbeddingProvider
from common.interfaces.llm import BaseLLMProvider
```

| Интерфейс | Кто реализует | Кто использует |
|-----------|--------------|---------------|
| `BaseGraphStore` | Neo4jGraphStore | raptor, concepts, topics |
| `BaseVectorStore` | QdrantVectorStore | raptor, retrieval |
| `BaseEmbeddingProvider` | HuggingFaceEmbedder | raptor, concepts, retrieval |
| `BaseLLMProvider` | OpenAILLM, DeepSeekLLM | raptor, concepts |

### Локальные (внутри step-модуля)

Используются только одним шагом. Определены рядом с бизнес-логикой:

```python
# steps/run_raptor/interfaces.py
from abc import ABC, abstractmethod

class BaseChunker(ABC):
    @abstractmethod
    def chunk(self, text: str) -> list[Chunk]: ...

class BaseSummarizer(ABC):
    @abstractmethod
    def summarize(self, texts: list[str]) -> list[str]: ...

class BaseKeywordExtractor(ABC):
    @abstractmethod
    def extract(self, text: str) -> list[Keyword]: ...
```

---

## 4. DI Container

Контейнер собирает все компоненты шага из провалидированного конфига через фабрики из `common.impl`:

```python
# steps/run_raptor/containers.py
from dependency_injector import containers, providers
from common.impl import create_embedding_provider, create_graph_store, create_vector_store, create_llm

class RaptorContainer(containers.DeclarativeContainer):
    config = providers.Dependency(instance_of=RaptorConfig)

    embedding_provider = providers.Resource(
        lambda cfg: create_embedding_provider(cfg.embeddings), cfg=config,
    )
    graph_store = providers.Singleton(
        lambda cfg: create_graph_store(cfg.graph), cfg=config,
    )
    vector_store = providers.Singleton(
        lambda cfg: create_vector_store(cfg.vectors), cfg=config,
    )
    llm = providers.Singleton(
        lambda cfg: create_llm(cfg.llm), cfg=config,
    )
    chunker = providers.Factory(
        _create_chunker, cfg=config, embedder=embedding_provider,
    )
    pipeline = providers.Factory(
        _create_pipeline, cfg=config,
        embedder=embedding_provider, chunker=chunker,
        vector_store=vector_store, graph_store=graph_store,
    )
```

Фабрики (`create_llm`, `create_graph_store`, ...) принимают провалидированный Pydantic-конфиг и только инстанцируют адаптер. Вся проверка схемы и `issubclass` уже произошла при `model_validate()`.

Это позволяет менять реализацию через YAML, не трогая код:
```yaml
embeddings:
  _class_: my_package.embeddings.OllamaEmbedder   # вместо HuggingFace
```

---

## 5. Business Logic

Бизнес-логика зависит только от интерфейсов, не от конкретных классов:

```python
# steps/run_raptor/pipeline.py
from common.interfaces import BaseEmbeddingProvider, BaseGraphStore, BaseVectorStore

class RaptorPipeline:
    def __init__(self, cfg, embedder, chunker, summarizer,
                 kw_extractor, vector_store, graph_store):
        self.cfg = cfg
        self.embedder = embedder          # BaseEmbeddingProvider
        self.chunker = chunker            # BaseChunker (локальный)
        self.summarizer = summarizer      # BaseSummarizer (локальный)
        self.kw_extractor = kw_extractor  # BaseKeywordExtractor (локальный)
        self.vector_store = vector_store  # BaseVectorStore (общий)
        self.graph_store = graph_store    # BaseGraphStore (общий)

    def process_file(self, path):
        chunks = self.chunker.chunk(text)
        embeddings = self.embedder.embed([c.text for c in chunks])
        self.vector_store.upsert("raptor_chunks", ids, embeddings, payloads)
        ...
```

---

## 6. CLI Entry Point

Собирает всё вместе через `step_command()` из common:

```python
# steps/run_raptor/__main__.py
from dependency_injector.wiring import Provide, inject
from common.step import step_command, create_container
from steps.run_raptor.schemas import RaptorConfig, RaptorOutput
from steps.run_raptor.pipeline import RaptorPipeline

def run(config: RaptorConfig) -> RaptorOutput:
    container = create_container(config, RaptorContainer)
    return _do_run(config, pipeline=container.pipeline())

@inject
def _do_run(cfg: RaptorConfig, pipeline=Provide["pipeline"]):
    pipeline.init_stores()
    result = pipeline.process_file(cfg.input_file)
    return RaptorOutput(
        chunks_count=result.chunks_count,
        concepts_count=result.concepts_count,
    )

cli = step_command("run_raptor", RaptorConfig, RaptorOutput, run)

if __name__ == "__main__":
    cli()
```

Запуск:
```bash
python -m steps.run_raptor run -o "chunker.max_tokens=512"
python -m steps.run_raptor validate
python -m steps.run_raptor show-config
```

---

## Минимальный Step (без DI)

Если шагу не нужны внешние зависимости (stores, LLM), можно использовать упрощённый вариант — без контейнера:

```python
# steps/parse_documents/__main__.py
from common.step import step_command
from steps.parse_documents.schemas import ParseConfig, ParseOutput
from steps.parse_documents.structurizer import process_csv

def run(config: ParseConfig) -> ParseOutput:
    count = 0
    for result, out_file in process_csv(config.input_file):
        count += 1
    return ParseOutput(file_count=count, output_dir=config.output_dir)

cli = step_command("parse_documents", ParseConfig, ParseOutput, run)

if __name__ == "__main__":
    cli()
```

---

## Логирование (logging/)

Единая подсистема логирования на базе **structlog** + **Rich**. Все steps используют одни и те же настройки через `setup_logging()`, вызываемый в `step_command()`.

### Нейминг логеров

```
steps.<step_name>              — бизнес-логика шага
steps.<step_name>.<component>  — подкомпонент внутри шага
common.<submodule>            — инфраструктурные модули
```

Примеры:
```python
log = get_logger("steps.run_raptor")            # главный логер шага
log = get_logger("steps.run_raptor.chunker")     # логер компонента
log = get_logger("steps.build_concepts")          # другой шаг
log = get_logger("common.config")                 # инфраструктура
```

### setup_logging()

Вызывается один раз при старте step (внутри `step_command()`):

```python
from common.logging import setup_logging

setup_logging(level="INFO", log_file="logs/raptor.jsonl")
```

- **Консоль** → RichHandler (цветной, человеческий вывод с трейсбеками)
- **Файл** → JSON lines через structlog (структурированный, для ELK/Grafana)
- **Шумные библиотеки** (httpx, openai, neo4j, qdrant_client и т.д.) → приглушены до WARNING

### get_logger()

```python
from common.logging import get_logger

log = get_logger("steps.run_raptor")
log.info("chunking_started", file=path, max_tokens=256)
log.warning("chunk_too_large", tokens=1024, limit=512)
log.error("store_failed", error=str(exc))
```

Все ключ-значение после message автоматически попадают в JSON-вывод файла.

### Визуальные хелперы

```python
from common.logging import log_stage_banner, log_json, get_console, set_stage_icon

log_stage_banner("EMBED", "max_tokens=256, model=sergeyzh/BERTA")
# ━━━━━━━━━━━━ 🧩 EMBED (max_tokens=256, model=sergeyzh/BERTA) ━━━━━━━━━━━━

# Иконки загружаются из common/logging/conf/icons.yaml, можно переопределить:
set_stage_icon("CHUNK", "🔧")  # программно
# или через YAML-конфиг:
#   logging.icons.CHUNK = "🔧"

log_json("config", cfg.model_dump())
# ┌─ config ──────────────────┐
# │ {                         │
# │   "max_tree_levels": 3,  │
# │   ...                     │
# │ }                         │
# └───────────────────────────┘

console = get_console()
console.print("[green]✓ Done[/green]")
```

### StepNameFilter

Автоматически извлекает имя step из имени логера и добавляет в `record.step_name`:
- `steps.run_raptor` → `step_name="run_raptor"`
- `steps.run_raptor.chunker` → `step_name="run_raptor"`
- `common.config` → `step_name=""`

Используется в JSON-форматтере для фильтрации логов по шагу.

### Логирование LLM-вызовов

Каждый вызов LLM логируется через `timed_llm_call` (sync) или `async_timed_llm_call` (async) — Rich-панель + структурированный лог:

```python
from common.logging import get_logger, timed_llm_call, async_timed_llm_call

log = get_logger("steps.run_raptor")

# Sync
with timed_llm_call(log, "summarizer", model="gpt-4o") as ctx:
    response = llm.invoke(messages)
    ctx.record(response)

# Async
async with async_timed_llm_call(log, "concept_extractor", model="gpt-4o") as ctx:
    response = await llm.ainvoke(messages)
    ctx.record(response)
```

При ошибке — автоматическая классификация (`timeout` / `rate_limit` / `server_error` / `unknown`) и красная панель.

#### log_llm_call — тонкая настройка через partial

Для преднастройки стиля логирования под конкретный контекст:

```python
from functools import partial
from common.logging import log_llm_call

# Критичный вызов — красная рамка, без вывода
log_critical = partial(log_llm_call,
    icon="🔴", panel_style="red",
    show_output=False, max_output_chars=200,
)

# Фоновый вызов — приглушённый
log_bg = partial(log_llm_call,
    icon="🟢", panel_style="dim",
    show_tokens=False, show_model=False,
)

log_critical(log, "intent_classifier", response=resp, model="gpt-4o", elapsed_sec=1.23)
```

Параметры `log_llm_call`:
| Параметр | По умолчанию | Описание |
|----------|-------------|----------|
| `show_panel` | `True` | Рисовать Rich-панель |
| `show_tokens` | `True` | Показывать токены |
| `show_output` | `True` | Показывать текст ответа |
| `show_timing` | `True` | Показывать время |
| `show_model` | `True` | Показывать модель |
| `max_output_chars` | `500` | Обрезка текста ответа |
| `icon` | `"🤖"` | Иконка в заголовке |
| `panel_style` | `"bright_blue"` | Стиль рамки |
| `error_category` | `None` | Переопределить классификацию ошибки |

### Логирование embedding-вызовов

Аналогично — `timed_embedding_call` / `async_timed_embedding_call`:

```python
from common.logging import timed_embedding_call, async_timed_embedding_call

# Sync
with timed_embedding_call(log, "chunk_embeddings", model="text-embedding-3-small") as ctx:
    vectors = embedder.embed_documents(texts)
    ctx.record(len(vectors), dim=len(vectors[0]))

# Async
async with async_timed_embedding_call(log, "chunk_embeddings") as ctx:
    vectors = await embedder.aembed_documents(texts)
    ctx.record(len(vectors), dim=len(vectors[0]))
```

`log_embedding_call` также поддерживает `functools.partial` для настройки отображения.

---

## Контракты (contracts/)

Доменные модели, которые используются несколькими модулями:

### Идентичность

```python
class PrincipalContext(BaseModel):
    principal_id: str
    principal_type: Literal["human", "agent", "service", "workflow"]
    display_name: str
    tenant_id: str
    roles: list[str]
    groups: list[str]
    auth_level: int = 0
    mfa: bool = False
    delegated_by: str | None = None
    session_id: str | None = None
    dialog_id: str | None = None
    workflow_id: str | None = None
```

### Ресурс

```python
class VaultResource(BaseModel):
    resource_id: str
    resource_type: Literal["vault_file", "vault_folder", "block", "generated_artifact"]
    vault_id: str
    tenant_id: str
    path: str
    owner_id: str | None = None
    visibility: str = "private"
    sensitivity: str = "normal"
    acl_labels: list[str] = []
    content_hash: str | None = None
    metadata_hash: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
```

### Политика

```python
class PolicyRequest(BaseModel):
    principal: PrincipalContext
    resource_ref: str
    action: str
    purpose: str
    context: dict = {}

class PolicyDecision(BaseModel):
    allowed: bool
    decision: Literal["allow", "deny", "request_approval"]
    reason: str = ""
    matched_rules: list[str] = []
    required_approval_from: list[str] = []
    max_scope: str | None = None
    ttl: int | None = None
    obligations: list[str] = []
```

### Lineage

```python
class SourceRef(BaseModel):
    vault_id: str
    resource_id: str
    path: str
    block_id: str | None = None
    heading_path: str | None = None
    content_hash: str | None = None
    acl_snapshot_id: str | None = None

class DerivedArtifact(BaseModel):
    artifact_id: str
    artifact_type: Literal["chunk", "embedding", "summary", "concept", "graph_node", "graph_edge", "answer", "pipeline_output"]
    tenant_id: str
    source_refs: list[SourceRef]
    source_hashes: list[str] = []
    inherited_acl_labels: list[str] = []
    owner_id: str | None = None
    created_by: str | None = None
    created_by_type: Literal["human", "agent", "service", "workflow"] = "service"
    workflow_id: str | None = None
    review_status: Literal["draft", "reviewed", "approved", "rejected"] = "draft"
    confidence: float | None = None
```

### Аудит

```python
class AuditEvent(BaseModel):
    event_id: str
    event_type: str
    principal_id: str
    tenant_id: str
    resource_ref: str | None = None
    action: str | None = None
    purpose: str | None = None
    decision: str | None = None
    workflow_id: str | None = None
    dialog_id: str | None = None
    correlation_id: str | None = None
    timestamp: datetime
```

---

## Порты (ports/)

Все внешние зависимости подключаются через порты (ABC). Ядро зависит от интерфейсов, адаптеры — от реализаций. Порты отличаются от `interfaces/` тем, что инкапсулируют **внешние** подсистемы (Keycloak, Kafka, S3), тогда как interfaces — внутренние технические контракты (хранилища, эмбеддинги).

### IdentityProviderPort

```python
class IdentityProviderPort(ABC):
    @abstractmethod
    def resolve(self, token: str) -> PrincipalContext:
        """Преобразовать auth-токен в PrincipalContext."""
```

| Адаптер | Среда |
|---------|-------|
| `LocalIdentityProvider` | dev / test — заглушка без реальной аутентификации |
| `KeycloakIdentityProvider` | production — JWT → Keycloak userinfo |

### PolicyDecisionPort

```python
class PolicyDecisionPort(ABC):
    @abstractmethod
    def evaluate(self, request: PolicyRequest) -> PolicyDecision:
        """Проверить права доступа principal → resource → action."""
```

| Адаптер | Среда |
|---------|-------|
| `VaultAclPolicyAdapter` | MVP — проверка ACL из frontmatter vault-файлов |
| `ACLServiceClient` | production — внешний ACL-сервис |

### GrantRequestPort

```python
class GrantRequestPort(ABC):
    @abstractmethod
    def request(self, principal: PrincipalContext, resource_ref: str,
                action: str, reason: str) -> str:
        """Создать запрос на доступ; вернуть grant_id."""

    @abstractmethod
    def status(self, grant_id: str) -> Literal["pending", "approved", "denied"]:
        """Проверить статус запроса."""
```

| Адаптер | Среда |
|---------|-------|
| `InMemoryGrantRequest` | dev — запросы хранятся в памяти |
| `TemporalGrantWorkflow` | production — Temporal workflow с approval-цепочкой |

### AuditSinkPort

```python
class AuditSinkPort(ABC):
    @abstractmethod
    def write(self, event: AuditEvent) -> None:
        """Записать событие аудита."""
```

| Адаптер | Среда |
|---------|-------|
| `JsonlAuditSink` | dev — JSON Lines файл |
| `PostgresAuditSink` | production — PostgreSQL-таблица |
| `KafkaAuditSink` | production — Kafka topic |

### LineageStorePort

```python
class LineageStorePort(ABC):
    @abstractmethod
    def save(self, artifact: DerivedArtifact) -> None:
        """Сохранить происхождение артефакта."""

    @abstractmethod
    def get(self, artifact_id: str) -> DerivedArtifact | None:
        """Получить артефакт по ID."""

    @abstractmethod
    def find_by_source(self, source_ref: SourceRef) -> list[DerivedArtifact]:
        """Найти все артефакты, производные от источника."""
```

| Адаптер | Среда |
|---------|-------|
| `SqliteLineageStore` | dev — SQLite |
| `PostgresLineageStore` | production — PostgreSQL |

### VaultStoragePort

```python
class VaultStoragePort(ABC):
    @abstractmethod
    def read_file(self, path: str) -> str:
        """Прочитать файл vault."""

    @abstractmethod
    def list_files(self, prefix: str = "") -> list[str]:
        """Список файлов по префиксу."""

    @abstractmethod
    def write_file(self, path: str, content: str) -> None:
        """Записать файл в vault."""
```

| Адаптер | Среда |
|---------|-------|
| `LocalFileSystemStorage` | dev — локальная директория с Obsidian vault |
| `S3Storage` | production — S3-совместимое хранилище |
| `WebDAVStorage` | production — WebDAV |
| `GitStorage` | production — Git-репозиторий |

### EventPublisherPort

```python
class EventPublisherPort(ABC):
    @abstractmethod
    def publish(self, topic: str, key: str, payload: dict) -> None:
        """Опубликовать событие в топик."""
```

| Адаптер | Среда |
|---------|-------|
| `InMemoryEventPublisher` | dev — in-process callback |
| `KafkaEventPublisher` | production — Kafka |
| `RedpandaEventPublisher` | production — Redpanda |

### Сводная таблица портов

| Порт | Назначение | MVP-адаптер | Production-адаптер |
|------|-----------|-------------|-------------------|
| `IdentityProviderPort` | Идентичность пользователя | LocalIdentityProvider | KeycloakIdentityProvider |
| `PolicyDecisionPort` | Проверка прав доступа | VaultAclPolicyAdapter | ACLServiceClient |
| `GrantRequestPort` | Запросы доступа | InMemoryGrantRequest | TemporalGrantWorkflow |
| `AuditSinkPort` | Запись событий аудита | JsonlAuditSink | PostgresAuditSink / Kafka |
| `LineageStorePort` | Происхождение данных | SqliteLineageStore | PostgresLineageStore |
| `VaultStoragePort` | Доступ к файлам vault | LocalFileSystemStorage | S3 / WebDAV / Git |
| `EventPublisherPort` | Публикация событий | InMemoryEventPublisher | Kafka / Redpanda |

---

## Структура

```
common/
  __init__.py
  config/
    __init__.py           # load_config, validate, load_raw_config
    utils.py              # OmegaConf → dict helpers
    resolver.py           # resolve_class (dotted path → class + issubclass check)
  step/
    __init__.py           # StepConfig, StepOutput, step_command(), add_common_commands(), create_container()
  interfaces/
    __init__.py           # реэкспорт всех общих ABC
    stores.py             # BaseGraphStore
    vectors.py            # BaseVectorStore
    embeddings.py         # BaseEmbeddingProvider
    llm.py                # BaseLLMProvider
  impl/
    __init__.py           # фабрики (create_llm, create_graph_store, ...) + discriminated unions + provider maps
    _base.py              # _AdapterConfig — базовый конфиг с issubclass-валидацией
    graph/
      __init__.py
      neo4j_store.py      # Neo4jGraphStore + Neo4jGraphConfig
    vectors/
      __init__.py
      qdrant_store.py     # QdrantVectorStore + QdrantVectorConfig
    embeddings/
      __init__.py
      huggingface.py      # HuggingFaceEmbeddingProvider + HuggingFaceEmbeddingConfig
      ollama.py           # OllamaEmbeddingProvider + OllamaEmbeddingConfig
      openai_compat.py    # OpenAICompatEmbeddingProvider + OpenAICompatEmbeddingConfig
    llm/
      __init__.py
      openai_compat.py    # OpenAICompatLLMProvider + OpenAICompatLLMConfig
      ollama.py           # OllamaLLMProvider + OllamaLLMConfig
  logging/
    __init__.py           # реэкспорт всех публичных функций
    setup.py              # StepNameFilter, setup_logging, get_logger, get_console, log_stage_banner, log_json, set_stage_icon
    llm.py                # log_llm_call, timed_llm_call, async_timed_llm_call
    embeddings.py         # log_embedding_call, timed_embedding_call, async_timed_embedding_call
    conf/
      icons.yaml          # иконки для log_stage_banner (переопределяемые)
  contracts/
    __init__.py           # реэкспорт доменных моделей
    identity.py           # PrincipalContext                     [спецификация — к реализации]
    resources.py          # VaultResource                        [спецификация — к реализации]
    policy.py             # PolicyRequest, PolicyDecision         [спецификация — к реализации]
    lineage.py            # SourceRef, DerivedArtifact           [спецификация — к реализации]
    audit.py              # AuditEvent                          [спецификация — к реализации]
  ports/
    __init__.py           # реэкспорт всех портов               [спецификация — к реализации]
    identity.py           # IdentityProviderPort                 [спецификация — к реализации]
    policy.py             # PolicyDecisionPort                   [спецификация — к реализации]
    grants.py             # GrantRequestPort                     [спецификация — к реализации]
    audit.py              # AuditSinkPort                        [спецификация — к реализации]
    lineage.py            # LineageStorePort                     [спецификация — к реализации]
    vault.py              # VaultStoragePort                     [спецификация — к реализации]
    events.py             # EventPublisherPort                   [спецификация — к реализации]
```

> **Статус реализации.** `config/`, `step/`, `interfaces/`, `logging/` — полностью реализованы и готовы к использованию.
> `contracts/` и `ports/` — описаны как спецификация выше; Python-файлы будут созданы при реализации модулей `acl/` и `vault_tools/`.