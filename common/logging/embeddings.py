"""Embedding batch call instrumentation — Rich panel + structured log.

Wraps embedding calls (sync and async) with timing, vector count, and model info::

    with timed_embedding_call(logger, "chunk_embeddings", model="text-embedding-3-small") as ctx:
        vectors = embedder.embed_documents(texts)
        ctx.record(len(vectors), dim=len(vectors[0]))

    # Or directly:
    log_embedding_call(logger, "chunk_embeddings",
        vector_count=128, dim=1536, elapsed_sec=1.23, model="text-embedding-3-small")
"""
from __future__ import annotations

import time
from typing import Any

from rich.table import Table
from rich.panel import Panel

from common.logging.setup import get_console

__all__ = [
    "async_timed_embedding_call",
    "log_embedding_call",
    "timed_embedding_call",
]


# ── Main logging function ─────────────────────────────────────

def log_embedding_call(
    logger: Any,
    label: str,
    *,
    vector_count: int = 0,
    dim: int = 0,
    elapsed_sec: float = 0.0,
    model: str = "",
    batch_size: int = 0,
    # Rich panel display
    show_panel: bool = True,
    show_details: bool = True,
    # Visual
    icon: str = "🧩",
    panel_style: str = "magenta",
    # Extra structured fields
    **extra: Any,
) -> dict[str, Any]:
    """Log a single embedding call — Rich panel + structured log line.

    Designed for ``functools.partial`` pre-configuration::

        from functools import partial
        log_embed = partial(log_embedding_call,
            icon="🔢", panel_style="cyan", show_details=True,
        )

    Args:
        logger:        structlog BoundLogger.
        label:         Human-readable call label.
        vector_count:  Number of vectors produced.
        dim:           Embedding dimensionality.
        elapsed_sec:   Wall-clock time of the call.
        model:         Embedding model name.
        batch_size:    Number of input texts in the batch.
        show_panel:    Render Rich panel to console.
        show_details:  Show vector count and dimensionality in panel.
        icon:          Icon prefix for the panel title.
        panel_style:   Rich style for the panel border.
        **extra:       Additional structured fields for the log line.

    Returns:
        Dict with all fields for further use.
    """
    # ── Build result dict ───────────────────────────────────
    result: dict[str, Any] = {
        "label": label,
        "vector_count": vector_count,
        "dim": dim,
        "elapsed_sec": round(elapsed_sec, 3),
        "model": model,
        **extra,
    }
    if batch_size:
        result["batch_size"] = batch_size

    # ── Structured log line ─────────────────────────────────
    logger.info("embedding_call", **result)

    # ── Rich panel ─────────────────────────────────────────
    if show_panel:
        console = get_console()
        title = f"{icon} {label}"

        rows: list[tuple[str, str]] = []

        if model:
            rows.append(("Model", model))
        rows.append(("Time", f"{elapsed_sec:.2f}s"))

        if show_details:
            if vector_count:
                rows.append(("Vectors", str(vector_count)))
            if dim:
                rows.append(("Dim", str(dim)))
            if batch_size:
                rows.append(("Batch", str(batch_size)))
            # Throughput
            if vector_count and elapsed_sec > 0:
                rps = vector_count / elapsed_sec
                rows.append(("Rate", f"{rps:.1f} vec/s"))

        table = Table(show_header=False, box=None, padding=(0, 1))
        table.add_column("Key", style="dim")
        table.add_column("Value")

        for key, val in rows:
            table.add_row(key, val)

        panel = Panel(
            table,
            title=f"[bold]{title}[/bold]",
            border_style=panel_style,
            width=min(console.width, 80),
        )
        console.print(panel)

    return result


# ── Sync context manager ──────────────────────────────────────

class _TimedEmbeddingCall:
    """Sync context manager wrapping an embedding call with timing and logging."""

    __slots__ = ("_logger", "_label", "_kwargs", "_start", "_vector_count", "_dim")

    def __init__(self, logger: Any, label: str, **kwargs: Any) -> None:
        self._logger = logger
        self._label = label
        self._kwargs = kwargs
        self._start: float = 0.0
        self._vector_count: int = 0
        self._dim: int = 0

    def record(self, vector_count: int = 0, dim: int = 0, **override_kwargs: Any) -> None:
        """Set vector count and optional overrides."""
        self._vector_count = vector_count
        self._dim = dim
        self._kwargs.update(override_kwargs)

    def __enter__(self) -> _TimedEmbeddingCall:
        self._start = time.monotonic()
        return self

    def __exit__(self, exc_type: type | None, exc_val: BaseException | None,
                 exc_tb: Any) -> bool:
        elapsed = time.monotonic() - self._start
        log_embedding_call(
            self._logger, self._label,
            vector_count=self._vector_count,
            dim=self._dim,
            elapsed_sec=elapsed,
            **self._kwargs,
        )
        return False


def timed_embedding_call(logger: Any, label: str, **kwargs: Any) -> _TimedEmbeddingCall:
    """Sync context manager that times and logs an embedding call.

    Usage::

        with timed_embedding_call(logger, "chunk_embeddings", model="text-embedding-3-small") as ctx:
            vectors = embedder.embed_documents(texts)
            ctx.record(len(vectors), dim=len(vectors[0]))
    """
    return _TimedEmbeddingCall(logger, label, **kwargs)


# ── Async context manager ─────────────────────────────────────

class _AsyncTimedEmbeddingCall:
    """Async context manager wrapping an embedding call with timing and logging."""

    __slots__ = ("_logger", "_label", "_kwargs", "_start", "_vector_count", "_dim")

    def __init__(self, logger: Any, label: str, **kwargs: Any) -> None:
        self._logger = logger
        self._label = label
        self._kwargs = kwargs
        self._start: float = 0.0
        self._vector_count: int = 0
        self._dim: int = 0

    def record(self, vector_count: int = 0, dim: int = 0, **override_kwargs: Any) -> None:
        """Set vector count and optional overrides."""
        self._vector_count = vector_count
        self._dim = dim
        self._kwargs.update(override_kwargs)

    async def __aenter__(self) -> _AsyncTimedEmbeddingCall:
        self._start = time.monotonic()
        return self

    async def __aexit__(self, exc_type: type | None, exc_val: BaseException | None,
                        exc_tb: Any) -> bool:
        elapsed = time.monotonic() - self._start
        log_embedding_call(
            self._logger, self._label,
            vector_count=self._vector_count,
            dim=self._dim,
            elapsed_sec=elapsed,
            **self._kwargs,
        )
        return False


def async_timed_embedding_call(logger: Any, label: str, **kwargs: Any) -> _AsyncTimedEmbeddingCall:
    """Async context manager that times and logs an embedding call.

    Usage::

        async with async_timed_embedding_call(logger, "chunk_embeddings") as ctx:
            vectors = await embedder.aembed_documents(texts)
            ctx.record(len(vectors), dim=len(vectors[0]))
    """
    return _AsyncTimedEmbeddingCall(logger, label, **kwargs)
