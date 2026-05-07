"""Shared abstract interfaces — cross-step ABCs.

These are the interfaces that multiple steps depend on (stores, embeddings, etc.).
Step-specific interfaces are defined locally in each step module.

Principle: ``common.interfaces`` holds only the contracts that are shared
between two or more modules. If an interface is used by a single step,
it belongs inside that step's package.
"""
from common.interfaces.stores import BaseGraphStore
from common.interfaces.vectors import BaseVectorStore
from common.interfaces.embeddings import BaseEmbeddingProvider
from common.interfaces.llm import BaseLLMProvider

__all__ = [
    "BaseGraphStore",
    "BaseVectorStore",
    "BaseEmbeddingProvider",
    "BaseLLMProvider",
]
