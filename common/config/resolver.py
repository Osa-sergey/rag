"""Resolve a class from a dotted path and validate base class hierarchy.

Enables config-driven class replacement: the YAML config specifies a
``_class_`` dotted path (e.g. ``stores.neo4j.HuggingFaceEmbedder``),
and this module imports it and validates it's a subclass of the expected ABC.

Usage in a DI container factory::

    from common.config.resolver import resolve_class
    from common.interfaces import BaseEmbeddingProvider

    cls = resolve_class(cfg.embeddings.class_, BaseEmbeddingProvider)
    provider = cls(to_dictconfig(cfg.embeddings))
"""
from __future__ import annotations

import importlib
from typing import Type, TypeVar

T = TypeVar("T")


def resolve_class(dotted_path: str, base_class: Type[T]) -> Type[T]:
    """Import a class by dotted path and validate it's a subclass of *base_class*.

    Args:
        dotted_path: Fully-qualified class path (e.g. ``"stores.neo4j.Neo4jGraphStore"``).
        base_class: The ABC that the resolved class must inherit from.

    Returns:
        The resolved class (not an instance).

    Raises:
        ImportError: If the module cannot be imported or the class doesn't exist.
        TypeError: If the resolved object is not a class or not a subclass.
    """
    if not dotted_path or not isinstance(dotted_path, str):
        raise ImportError(
            f"_class_ must be a non-empty dotted path string, got: {dotted_path!r}"
        )

    parts = dotted_path.rsplit(".", 1)
    if len(parts) != 2:
        raise ImportError(
            f"_class_ must be in 'module.ClassName' format, got: {dotted_path!r}"
        )

    module_path, class_name = parts

    try:
        module = importlib.import_module(module_path)
    except ModuleNotFoundError as e:
        raise ImportError(
            f"Cannot import module '{module_path}' from _class_='{dotted_path}': {e}"
        ) from e

    cls = getattr(module, class_name, None)
    if cls is None:
        raise ImportError(
            f"Module '{module_path}' has no class '{class_name}' (_class_='{dotted_path}')"
        )

    if not isinstance(cls, type):
        raise TypeError(f"'{dotted_path}' resolves to {type(cls).__name__}, not a class")

    if not issubclass(cls, base_class):
        raise TypeError(
            f"Class '{dotted_path}' is not a subclass of {base_class.__name__}.\n"
            f"  Resolved: {cls.__mro__}\n"
            f"  Expected base: {base_class.__name__}"
        )

    return cls
