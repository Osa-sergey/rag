"""OpenAI-compatible embedding provider — DeepSeek, OpenRouter, etc.

Wraps ``langchain_openai.OpenAIEmbeddings``.
Constructor accepts ``OpenAICompatEmbeddingConfig`` (Pydantic model).
"""
from __future__ import annotations

from pydantic import Field

from common.impl._base import _AdapterConfig
from common.interfaces.embeddings import BaseEmbeddingProvider
from common.logging import get_logger

log = get_logger("common.impl.embeddings.openai_compat")


class OpenAICompatEmbeddingConfig(_AdapterConfig):
    """Config for OpenAI-compatible embedding provider.

    Fields:
        model_name:    Model identifier (e.g. ``"text-embedding-3-small"``).
        api_key:       API key for authentication.
        base_url:      API base URL.
        embedding_dim: Output vector dimensionality.
    """

    _adapter_dotted = "common.impl.embeddings.openai_compat.OpenAICompatEmbeddingProvider"
    _base_class = BaseEmbeddingProvider

    provider: str = "openai_compat"
    model_name: str = "text-embedding-3-small"
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    embedding_dim: int = Field(1536, ge=1)


class OpenAICompatEmbeddingProvider(BaseEmbeddingProvider):
    """Embedding provider using an OpenAI-compatible API.

    Args:
        cfg: ``OpenAICompatEmbeddingConfig`` instance.
    """

    ConfigClass = OpenAICompatEmbeddingConfig

    def __init__(self, cfg: OpenAICompatEmbeddingConfig) -> None:
        from langchain_openai import OpenAIEmbeddings

        self._model = OpenAIEmbeddings(
            model=cfg.model_name,
            openai_api_key=cfg.api_key,
            openai_api_base=cfg.base_url,
        )
        self._dim = cfg.embedding_dim
        self._model_name = cfg.model_name
        log.info("provider_initialized", model=self._model_name, dim=self._dim)

    @property
    def dimension(self) -> int:
        return self._dim

    @property
    def model_name(self) -> str:
        return self._model_name

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts."""
        return self._model.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query text."""
        return self._model.embed_query(text)
