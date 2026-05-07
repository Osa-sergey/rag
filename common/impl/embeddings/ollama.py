"""Ollama embedding provider.

Wraps ``langchain_ollama.OllamaEmbeddings``.
Constructor accepts ``OllamaEmbeddingConfig`` (Pydantic model).
"""
from __future__ import annotations

from pydantic import Field

from common.impl._base import _AdapterConfig
from common.interfaces.embeddings import BaseEmbeddingProvider
from common.logging import get_logger

log = get_logger("common.impl.embeddings.ollama")


class OllamaEmbeddingConfig(_AdapterConfig):
    """Config for Ollama embedding provider.

    Fields:
        model_name:    Ollama model tag (e.g. ``"nomic-embed-text"``).
        base_url:      Ollama API URL.
        embedding_dim: Output vector dimensionality.
    """

    _adapter_dotted = "common.impl.embeddings.ollama.OllamaEmbeddingProvider"
    _base_class = BaseEmbeddingProvider

    provider: str = "ollama"
    model_name: str = "nomic-embed-text"
    base_url: str = "http://localhost:11434"
    embedding_dim: int = Field(768, ge=1)


class OllamaEmbeddingProvider(BaseEmbeddingProvider):
    """Embedding provider using a locally-running Ollama model.

    Args:
        cfg: ``OllamaEmbeddingConfig`` instance.
    """

    ConfigClass = OllamaEmbeddingConfig

    def __init__(self, cfg: OllamaEmbeddingConfig) -> None:
        from langchain_ollama import OllamaEmbeddings

        self._model = OllamaEmbeddings(
            model=cfg.model_name,
            base_url=cfg.base_url,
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
