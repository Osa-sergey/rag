"""Concrete implementations of common.interfaces ABCs.

Factory functions create store/embedding/LLM providers from typed Pydantic
config models.  Each factory supports two resolution paths:

1. **``class_`` path** — ``cfg.class_`` holds a dotted path to a class.
   During config validation the class is resolved, its ``ConfigClass`` is
   found, and the raw data is validated against it.  The factory then
   simply instantiates the adapter from the already-validated config.
2. **``provider`` path** — discriminated-union config models select the
   correct adapter by ``provider`` field and validate at load time.

All validation — schema compliance **and** interface compliance (issubclass)
— happens during ``model_validate()`` / ``StepConfig.model_validate()``.
Factory functions only instantiate adapters — they never re-validate.

Usage::

    from common.impl import create_graph_store, create_llm
    from common.impl.llm.openai_compat import OpenAICompatLLMConfig

    # From a Pydantic config model
    llm_cfg = OpenAICompatLLMConfig(model_name="gpt-4o", api_key="sk-...")
    llm = create_llm(llm_cfg)

    # From a raw dict (Hydra/OmegaConf output) with class_ override
    from omegaconf import OmegaConf
    raw = OmegaConf.create({"class_": "common.impl.llm.ollama.OllamaLLMProvider", ...})
    llm = create_llm(raw)
"""
from __future__ import annotations

from typing import Annotated, Any, Union

from omegaconf import DictConfig, OmegaConf
from pydantic import BaseModel, Discriminator, Field, model_validator

from common.config.resolver import resolve_class
from common.interfaces.stores import BaseGraphStore
from common.interfaces.vectors import BaseVectorStore
from common.interfaces.embeddings import BaseEmbeddingProvider
from common.interfaces.llm import BaseLLMProvider

# ── Config + adapter class imports ─────────────────────────
# Heavy deps (langchain, neo4j, qdrant) are lazy-imported
# inside each Provider's __init__, so module-level import is safe.

from common.impl.graph.neo4j_store import Neo4jGraphConfig, Neo4jGraphStore
from common.impl.vectors.qdrant_store import QdrantVectorConfig, QdrantVectorStore
from common.impl.embeddings.huggingface import HuggingFaceEmbeddingConfig, HuggingFaceEmbeddingProvider
from common.impl.embeddings.ollama import OllamaEmbeddingConfig, OllamaEmbeddingProvider
from common.impl.embeddings.openai_compat import OpenAICompatEmbeddingConfig, OpenAICompatEmbeddingProvider
from common.impl.llm.openai_compat import OpenAICompatLLMConfig, OpenAICompatLLMProvider
from common.impl.llm.ollama import OllamaLLMConfig, OllamaLLMProvider

# ── Fallback configs for class_ resolution ──────────────────

class _CustomEmbeddingConfig(BaseModel):
    """Fallback for class_-based embedding providers.

    On validation, resolves the class by ``class_`` dotted path, checks
    that it has a ``ConfigClass``, and re-validates the raw data against
    it.  The resulting validated config replaces this object, so by the
    time StepConfig validation finishes, the field holds a proper
    adapter-specific config — not this fallback.
    """

    class_: str = Field(..., alias="_class_", description="Dotted path to adapter class")
    provider: str = "custom"

    model_config = {"extra": "allow", "populate_by_name": True}

    @model_validator(mode="before")
    @classmethod
    def _resolve_and_validate(cls, data: Any) -> Any:
        if isinstance(data, (dict, DictConfig)):
            raw = OmegaConf.to_container(data, resolve=True) if isinstance(data, DictConfig) else dict(data)
        else:
            return data

        class_path = raw.get("class_") or raw.get("_class_")
        if not class_path:
            return data

        adapter_cls = resolve_class(class_path, BaseEmbeddingProvider)
        config_cls = getattr(adapter_cls, "ConfigClass", None)
        if config_cls is None:
            raise TypeError(
                f"{adapter_cls.__name__} must declare a ConfigClass attribute "
                f"pointing to a Pydantic config model"
            )
        return config_cls.model_validate(raw)


class _CustomLLMConfig(BaseModel):
    """Fallback for class_-based LLM providers."""

    class_: str = Field(..., alias="_class_", description="Dotted path to adapter class")
    provider: str = "custom"

    model_config = {"extra": "allow", "populate_by_name": True}

    @model_validator(mode="before")
    @classmethod
    def _resolve_and_validate(cls, data: Any) -> Any:
        if isinstance(data, (dict, DictConfig)):
            raw = OmegaConf.to_container(data, resolve=True) if isinstance(data, DictConfig) else dict(data)
        else:
            return data

        class_path = raw.get("class_") or raw.get("_class_")
        if not class_path:
            return data

        adapter_cls = resolve_class(class_path, BaseLLMProvider)
        config_cls = getattr(adapter_cls, "ConfigClass", None)
        if config_cls is None:
            raise TypeError(
                f"{adapter_cls.__name__} must declare a ConfigClass attribute "
                f"pointing to a Pydantic config model"
            )
        return config_cls.model_validate(raw)


class _CustomGraphConfig(BaseModel):
    """Fallback for class_-based graph stores."""

    class_: str = Field(..., alias="_class_", description="Dotted path to adapter class")

    model_config = {"extra": "allow", "populate_by_name": True}

    @model_validator(mode="before")
    @classmethod
    def _resolve_and_validate(cls, data: Any) -> Any:
        if isinstance(data, (dict, DictConfig)):
            raw = OmegaConf.to_container(data, resolve=True) if isinstance(data, DictConfig) else dict(data)
        else:
            return data

        class_path = raw.get("class_") or raw.get("_class_")
        if not class_path:
            return data

        adapter_cls = resolve_class(class_path, BaseGraphStore)
        config_cls = getattr(adapter_cls, "ConfigClass", None)
        if config_cls is None:
            raise TypeError(
                f"{adapter_cls.__name__} must declare a ConfigClass attribute "
                f"pointing to a Pydantic config model"
            )
        return config_cls.model_validate(raw)


class _CustomVectorConfig(BaseModel):
    """Fallback for class_-based vector stores."""

    class_: str = Field(..., alias="_class_", description="Dotted path to adapter class")

    model_config = {"extra": "allow", "populate_by_name": True}

    @model_validator(mode="before")
    @classmethod
    def _resolve_and_validate(cls, data: Any) -> Any:
        if isinstance(data, (dict, DictConfig)):
            raw = OmegaConf.to_container(data, resolve=True) if isinstance(data, DictConfig) else dict(data)
        else:
            return data

        class_path = raw.get("class_") or raw.get("_class_")
        if not class_path:
            return data

        adapter_cls = resolve_class(class_path, BaseVectorStore)
        config_cls = getattr(adapter_cls, "ConfigClass", None)
        if config_cls is None:
            raise TypeError(
                f"{adapter_cls.__name__} must declare a ConfigClass attribute "
                f"pointing to a Pydantic config model"
            )
        return config_cls.model_validate(raw)


# ── Discriminated union types ────────────────────────────────

def _embed_discriminator(val) -> str:
    """Route to 'custom' when class_ is set, otherwise by provider."""
    if isinstance(val, dict):
        if val.get("class_") or val.get("_class_"):
            return "custom"
        return val.get("provider", "huggingface")
    if getattr(val, "class_", None) or getattr(val, "_class_", None):
        return "custom"
    return getattr(val, "provider", "huggingface")


def _llm_discriminator(val) -> str:
    """Route to 'custom' when class_ is set, otherwise by provider."""
    if isinstance(val, dict):
        if val.get("class_") or val.get("_class_"):
            return "custom"
        return val.get("provider", "openai_compat")
    if getattr(val, "class_", None) or getattr(val, "_class_", None):
        return "custom"
    return getattr(val, "provider", "openai_compat")


EmbeddingConfig = Annotated[
    Union[
        HuggingFaceEmbeddingConfig,
        OllamaEmbeddingConfig,
        OpenAICompatEmbeddingConfig,
        _CustomEmbeddingConfig,
    ],
    Discriminator(_embed_discriminator),
]

LLMConfig = Annotated[
    Union[
        OpenAICompatLLMConfig,
        OllamaLLMConfig,
        _CustomLLMConfig,
    ],
    Discriminator(_llm_discriminator),
]

def _graph_discriminator(val) -> str:
    """Route to 'custom' when class_ is set, otherwise by provider."""
    if isinstance(val, dict):
        if val.get("class_") or val.get("_class_"):
            return "custom"
        return val.get("provider", "neo4j")
    if getattr(val, "class_", None) or getattr(val, "_class_", None):
        return "custom"
    return getattr(val, "provider", "neo4j")


def _vector_discriminator(val) -> str:
    """Route to 'custom' when class_ is set, otherwise by provider."""
    if isinstance(val, dict):
        if val.get("class_") or val.get("_class_"):
            return "custom"
        return val.get("provider", "qdrant")
    if getattr(val, "class_", None) or getattr(val, "_class_", None):
        return "custom"
    return getattr(val, "provider", "qdrant")


GraphConfig = Annotated[
    Union[Neo4jGraphConfig, _CustomGraphConfig],
    Discriminator(_graph_discriminator),
]

VectorConfig = Annotated[
    Union[QdrantVectorConfig, _CustomVectorConfig],
    Discriminator(_vector_discriminator),
]

__all__ = [
    "create_graph_store",
    "create_vector_store",
    "create_embedding_provider",
    "create_llm",
    "GraphConfig",
    "VectorConfig",
    "EmbeddingConfig",
    "LLMConfig",
]

# ── Provider → adapter class maps ───────────────────────────

_PROVIDER_EMBEDDING_MAP = {
    "huggingface": HuggingFaceEmbeddingProvider,
    "ollama": OllamaEmbeddingProvider,
    "openai_compat": OpenAICompatEmbeddingProvider,
}

_PROVIDER_LLM_MAP = {
    "openai_compat": OpenAICompatLLMProvider,
    "ollama": OllamaLLMProvider,
}

_PROVIDER_GRAPH_MAP = {
    "neo4j": Neo4jGraphStore,
}

_PROVIDER_VECTOR_MAP = {
    "qdrant": QdrantVectorStore,
}

# ── Factory functions ────────────────────────────────────────

def _get_adapter_class(cfg, provider_map, base_class):
    """Look up adapter class by provider field.

    All issubclass checks have already passed during config validation.
    This function only maps provider → class for instantiation.
    """
    provider = getattr(cfg, "provider", None)
    cls = provider_map.get(provider)
    if cls:
        return cls

    # class_-based config: resolve via class_
    class_path = getattr(cfg, "class_", None)
    if class_path:
        return resolve_class(class_path, base_class)

    raise ValueError(f"Unknown {base_class.__name__} provider: {provider!r}")


def create_graph_store(cfg) -> BaseGraphStore:
    """Create a graph store from a validated config."""
    cls = _get_adapter_class(cfg, _PROVIDER_GRAPH_MAP, BaseGraphStore)
    return cls(cfg)


def create_vector_store(cfg) -> BaseVectorStore:
    """Create a vector store from a validated config."""
    cls = _get_adapter_class(cfg, _PROVIDER_VECTOR_MAP, BaseVectorStore)
    return cls(cfg)


def create_embedding_provider(cfg) -> BaseEmbeddingProvider:
    """Create an embedding provider from a validated config."""
    cls = _get_adapter_class(cfg, _PROVIDER_EMBEDDING_MAP, BaseEmbeddingProvider)
    return cls(cfg)


def create_llm(cfg) -> BaseLLMProvider:
    """Create an LLM provider from a validated config."""
    cls = _get_adapter_class(cfg, _PROVIDER_LLM_MAP, BaseLLMProvider)
    return cls(cfg)
