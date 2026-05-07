"""HuggingFace embedding provider with batch processing.

Wraps ``langchain_huggingface.HuggingFaceEmbeddings``.
Constructor accepts ``HuggingFaceEmbeddingConfig`` (Pydantic model).
Includes thread-safe batching from the old code.
"""
from __future__ import annotations

import os
import threading
from typing import Any

from pydantic import Field

from common.impl._base import _AdapterConfig
from common.interfaces.embeddings import BaseEmbeddingProvider
from common.logging import get_logger

log = get_logger("common.impl.embeddings.huggingface")


class HuggingFaceEmbeddingConfig(_AdapterConfig):
    """Config for HuggingFace embedding provider.

    Fields:
        model_name:    HuggingFace Hub model ID (used when ``local_path`` is not set).
        local_path:    Path to a local model directory. Takes precedence over ``model_name``.
        embedding_dim: Output vector dimensionality.
        batch_size:    Number of texts per embedding sub-batch.
        model_kwargs:  Extra kwargs passed to HuggingFace model constructor.
        encode_kwargs: Extra kwargs passed to ``model.encode()``.
    """

    _adapter_dotted = "common.impl.embeddings.huggingface.HuggingFaceEmbeddingProvider"
    _base_class = BaseEmbeddingProvider

    provider: str = "huggingface"
    model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    local_path: str | None = None
    embedding_dim: int = Field(384, ge=1)
    batch_size: int = Field(32, ge=1)
    model_kwargs: dict[str, Any] = Field(default_factory=dict)
    encode_kwargs: dict[str, Any] = Field(default_factory=lambda: {"normalize_embeddings": True})


class HuggingFaceEmbeddingProvider(BaseEmbeddingProvider):
    """Embedding provider using a local HuggingFace model.

    Supports batched embedding with a thread lock for model safety.

    Args:
        cfg: ``HuggingFaceEmbeddingConfig`` instance.
    """

    ConfigClass = HuggingFaceEmbeddingConfig

    def __init__(self, cfg: HuggingFaceEmbeddingConfig) -> None:
        from langchain_huggingface import HuggingFaceEmbeddings

        self._lock = threading.Lock()
        self._batch_size = cfg.batch_size
        self._dim = cfg.embedding_dim

        # Prefer local_path if set and directory exists; fallback to model_name (HF Hub)
        if cfg.local_path and os.path.isdir(cfg.local_path):
            model_id = cfg.local_path
        else:
            model_id = cfg.model_name

        self._model_name = model_id

        self._model = HuggingFaceEmbeddings(
            model_name=model_id,
            model_kwargs=cfg.model_kwargs,
            encode_kwargs={**cfg.encode_kwargs, "batch_size": self._batch_size},
        )
        log.info("provider_initialized", model=model_id, dim=self._dim, batch_size=self._batch_size)

    @property
    def dimension(self) -> int:
        return self._dim

    @property
    def model_name(self) -> str:
        return self._model_name

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts, processing in sub-batches for memory safety."""
        if len(texts) <= self._batch_size:
            return self._embed_batch(texts)

        all_embeddings: list[list[float]] = []
        for i in range(0, len(texts), self._batch_size):
            batch = texts[i : i + self._batch_size]
            all_embeddings.extend(self._embed_batch(batch))
        return all_embeddings

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query text."""
        with self._lock:
            return self._model.embed_query(text)

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Embed a single batch under the thread lock."""
        with self._lock:
            return self._model.embed_documents(texts)
