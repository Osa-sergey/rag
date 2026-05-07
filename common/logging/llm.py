"""Universal LLM call instrumentation — Rich panel + structured log.

Wraps every LLM invocation and produces:
    * one Rich console panel (tokens, timing, model, error classification)
    * one structured structlog line (machine-readable)

Supports both sync and async invocation::

    # Sync
    with timed_llm_call(logger, "intent_classifier") as ctx:
        response = llm.invoke(messages)
        ctx.record(response, model="gpt-4o")

    # Async
    async with async_timed_llm_call(logger, "intent_classifier") as ctx:
        response = await llm.ainvoke(messages)
        ctx.record(response, model="gpt-4o")

Fine-grained control via :func:`log_llm_call` with many parameters,
designed for ``functools.partial``::

    from functools import partial

    log_my_llm = partial(log_llm_call,
        show_panel=True,
        show_tokens=True,
        show_output=True,
        max_output_chars=500,
        icon="🤖",
    )
    log_my_llm(logger, label, response=response, ...)
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager, contextmanager
from typing import Any, AsyncIterator, Iterator

from rich.table import Table
from rich.panel import Panel

from common.logging.setup import get_console, get_logger as _get_logger

__all__ = [
    "async_timed_llm_call",
    "log_llm_call",
    "timed_llm_call",
]


# ── Error classification ──────────────────────────────────────

def _classify_llm_error(exc: BaseException) -> str:
    """Classify an LLM error by duck-typed inspection.

    Returns one of: ``timeout``, ``rate_limit``, ``server_error``, ``unknown``.
    """
    # OpenAI-style: exc.status_code
    code = getattr(exc, "status_code", None)
    if code is None:
        code = getattr(exc, "http_status", None)

    if code is not None:
        try:
            code = int(code)
        except (TypeError, ValueError):
            pass
        else:
            if code == 429:
                return "rate_limit"
            if code >= 500:
                return "server_error"
            if code == 408:
                return "timeout"

    # Heuristic: timeout keywords in message
    msg = str(exc).lower()
    if "timeout" in msg or "timed out" in msg:
        return "timeout"
    if "rate" in msg or "429" in msg:
        return "rate_limit"
    if "server" in msg or "5xx" in msg or "500" in msg or "502" in msg or "503" in msg:
        return "server_error"

    return "unknown"


# ── Response output extraction ────────────────────────────────

def _extract_response_output(response: Any) -> str:
    """Extract readable text from various LLM response shapes.

    Handles: LangChain BaseMessage, dict with ``raw``/``parsed`` keys,
    plain strings, and falls back to ``str()``.
    """
    # LangChain BaseMessage
    content = getattr(response, "content", None)
    if content is not None:
        if isinstance(content, str):
            return content
        # Some models return list of content blocks
        if isinstance(content, list):
            parts = []
            for block in content:
                if isinstance(block, str):
                    parts.append(block)
                elif isinstance(block, dict):
                    parts.append(block.get("text", str(block)))
            return "\n".join(parts)
        return str(content)

    # Dict with raw/parsed keys
    if isinstance(response, dict):
        if "parsed" in response:
            return str(response["parsed"])
        if "raw" in response:
            raw = response["raw"]
            return _extract_response_output(raw)
        # Fallback: try common keys
        for key in ("text", "output", "result", "answer"):
            if key in response:
                return str(response[key])

    return str(response)


# ── Token stats extraction ────────────────────────────────────

def _extract_token_stats(response: Any) -> dict[str, int]:
    """Extract token usage from LLM response metadata.

    Handles: OpenAI response_metadata, usage dict, Anthropic usage, etc.
    Returns dict with keys: ``prompt_tokens``, ``completion_tokens``, ``total_tokens``.
    """
    stats: dict[str, int] = {}

    # Try response_metadata (LangChain standard)
    meta = getattr(response, "response_metadata", None)
    if meta and isinstance(meta, dict):
        token_usage = meta.get("token_usage") or meta.get("usage")
        if isinstance(token_usage, dict):
            stats["prompt_tokens"] = token_usage.get("prompt_tokens", 0)
            stats["completion_tokens"] = token_usage.get("completion_tokens", 0) or token_usage.get("total_tokens", 0)
            stats["total_tokens"] = token_usage.get("total_tokens", 0)

    # Try usage_metadata (newer LangChain)
    if not stats:
        usage_meta = getattr(response, "usage_metadata", None)
        if usage_meta and isinstance(usage_meta, dict):
            stats["prompt_tokens"] = usage_meta.get("input_tokens", 0) or usage_meta.get("prompt_tokens", 0)
            stats["completion_tokens"] = usage_meta.get("output_tokens", 0) or usage_meta.get("completion_tokens", 0)
            stats["total_tokens"] = usage_meta.get("total_tokens", 0)

    # Try direct .usage attribute (some SDKs)
    if not stats:
        usage = getattr(response, "usage", None)
        if usage:
            stats["prompt_tokens"] = getattr(usage, "prompt_tokens", 0) or getattr(usage, "input_tokens", 0)
            stats["completion_tokens"] = getattr(usage, "completion_tokens", 0) or getattr(usage, "output_tokens", 0)
            stats["total_tokens"] = getattr(usage, "total_tokens", 0)

    # Compute total if missing
    if stats and not stats.get("total_tokens"):
        stats["total_tokens"] = stats.get("prompt_tokens", 0) + stats.get("completion_tokens", 0)

    return stats


# ── Main logging function ─────────────────────────────────────

def log_llm_call(
    logger: Any,
    label: str,
    *,
    # Response / error
    response: Any = None,
    error: BaseException | None = None,
    # Timing
    elapsed_sec: float = 0.0,
    # Model info
    model: str = "",
    # Token stats (auto-extracted from response if not provided)
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    total_tokens: int | None = None,
    # Rich panel display
    show_panel: bool = True,
    show_tokens: bool = True,
    show_output: bool = True,
    show_timing: bool = True,
    show_model: bool = True,
    max_output_chars: int = 500,
    # Visual
    icon: str = "🤖",
    panel_style: str = "bright_blue",
    # Error
    error_category: str | None = None,
    # Extra structured fields
    **extra: Any,
) -> dict[str, Any]:
    """Log a single LLM call — Rich panel + structured log line.

    Designed for ``functools.partial`` pre-configuration::

        from functools import partial
        log_critical = partial(log_llm_call,
            icon="🔴", panel_style="red",
            show_output=False, max_output_chars=200,
        )
        log_critical(logger, "intent_classifier", response=resp, model="gpt-4o")

    Args:
        logger:         structlog BoundLogger (from :func:`get_logger`).
        label:          Human-readable call label (e.g. ``"intent_classifier"``).
        response:       LLM response object (LangChain BaseMessage, dict, etc.).
        error:          Exception if the call failed.
        elapsed_sec:    Wall-clock time of the call.
        model:          Model name (e.g. ``"gpt-4o"``, ``"claude-3-opus"``).
        prompt_tokens:  Override prompt token count (auto-extracted if None).
        completion_tokens: Override completion token count.
        total_tokens:   Override total token count.
        show_panel:     Render Rich panel to console.
        show_tokens:    Show token stats in panel.
        show_output:    Show truncated LLM output in panel.
        show_timing:    Show elapsed time in panel.
        show_model:    Show model name in panel.
        max_output_chars: Truncate output text to this many characters.
        icon:           Icon prefix for the panel title.
        panel_style:    Rich style for the panel border.
        error_category: Override error classification (auto-detected if None).
        **extra:        Additional structured fields for the log line.

    Returns:
        Dict with all extracted/computed fields for further use.
    """
    is_error = error is not None

    # ── Extract token stats ────────────────────────────────
    token_stats: dict[str, int] = {}
    if response is not None:
        token_stats = _extract_token_stats(response)

    # Apply overrides
    if prompt_tokens is not None:
        token_stats["prompt_tokens"] = prompt_tokens
    if completion_tokens is not None:
        token_stats["completion_tokens"] = completion_tokens
    if total_tokens is not None:
        token_stats["total_tokens"] = total_tokens

    # ── Error classification ────────────────────────────────
    err_cat = error_category
    if is_error and err_cat is None:
        err_cat = _classify_llm_error(error)

    # ── Build result dict ───────────────────────────────────
    result: dict[str, Any] = {
        "label": label,
        "elapsed_sec": round(elapsed_sec, 3),
        "model": model,
        "status": "error" if is_error else "ok",
        **token_stats,
        **extra,
    }
    if err_cat:
        result["error_category"] = err_cat
    if is_error:
        result["error_type"] = type(error).__name__
        result["error_message"] = str(error)[:200]

    # ── Structured log line ─────────────────────────────────
    log_fn = logger.error if is_error else logger.info
    log_fn("llm_call", **result)

    # ── Rich panel ─────────────────────────────────────────
    if show_panel:
        console = get_console()
        title = f"{icon} {label}"

        rows: list[tuple[str, str]] = []

        if show_model and model:
            rows.append(("Model", model))

        if show_timing:
            rows.append(("Time", f"{elapsed_sec:.2f}s"))

        if show_tokens and token_stats:
            rows.append(("Prompt", str(token_stats.get("prompt_tokens", "?"))))
            rows.append(("Completion", str(token_stats.get("completion_tokens", "?"))))
            rows.append(("Total", str(token_stats.get("total_tokens", "?"))))

        if is_error:
            rows.append(("Error", f"[red]{type(error).__name__}: {str(error)[:100]}[/red]"))
            if err_cat:
                rows.append(("Category", err_cat))

        table = Table(show_header=False, box=None, padding=(0, 1))
        table.add_column("Key", style="dim")
        table.add_column("Value")

        for key, val in rows:
            table.add_row(key, val)

        # Output preview
        output_text = ""
        if show_output and not is_error and response is not None:
            output_text = _extract_response_output(response)
            if len(output_text) > max_output_chars:
                output_text = output_text[:max_output_chars] + "…"

        style = "red" if is_error else panel_style
        panel = Panel(
            table if not output_text else f"{table}\n[dim]{output_text}[/dim]",
            title=f"[bold]{title}[/bold]",
            border_style=style,
            width=min(console.width, 90),
        )
        console.print(panel)

    return result


# ── Sync context manager ──────────────────────────────────────

class _TimedLLMCall:
    """Sync context manager wrapping an LLM call with timing and logging."""

    __slots__ = ("_logger", "_label", "_kwargs", "_start", "_error", "_response")

    def __init__(self, logger: Any, label: str, **kwargs: Any) -> None:
        self._logger = logger
        self._label = label
        self._kwargs = kwargs
        self._start: float = 0.0
        self._error: BaseException | None = None
        self._response: Any = None

    @property
    def response(self) -> Any:
        return self._response

    @response.setter
    def response(self, value: Any) -> None:
        self._response = value

    def record(self, response: Any, **override_kwargs: Any) -> None:
        """Set the response and optional overrides. Call inside the ``with`` block."""
        self._response = response
        self._kwargs.update(override_kwargs)

    def __enter__(self) -> _TimedLLMCall:
        self._start = time.monotonic()
        return self

    def __exit__(self, exc_type: type | None, exc_val: BaseException | None,
                 exc_tb: Any) -> bool:
        elapsed = time.monotonic() - self._start
        if exc_val is not None:
            self._kwargs["error"] = exc_val
        if self._response is not None:
            self._kwargs["response"] = self._response
        log_llm_call(
            self._logger, self._label,
            elapsed_sec=elapsed,
            **self._kwargs,
        )
        return False  # don't suppress exceptions


def timed_llm_call(logger: Any, label: str, **kwargs: Any) -> _TimedLLMCall:
    """Sync context manager that times and logs an LLM call.

    Usage::

        with timed_llm_call(logger, "intent_classifier", model="gpt-4o") as ctx:
            response = llm.invoke(messages)
            ctx.record(response)

    All ``**kwargs`` are forwarded to :func:`log_llm_call`.
    """
    return _TimedLLMCall(logger, label, **kwargs)


# ── Async context manager ─────────────────────────────────────

class _AsyncTimedLLMCall:
    """Async context manager wrapping an LLM call with timing and logging."""

    __slots__ = ("_logger", "_label", "_kwargs", "_start", "_error", "_response")

    def __init__(self, logger: Any, label: str, **kwargs: Any) -> None:
        self._logger = logger
        self._label = label
        self._kwargs = kwargs
        self._start: float = 0.0
        self._error: BaseException | None = None
        self._response: Any = None

    @property
    def response(self) -> Any:
        return self._response

    @response.setter
    def response(self, value: Any) -> None:
        self._response = value

    def record(self, response: Any, **override_kwargs: Any) -> None:
        """Set the response and optional overrides."""
        self._response = response
        self._kwargs.update(override_kwargs)

    async def __aenter__(self) -> _AsyncTimedLLMCall:
        self._start = time.monotonic()
        return self

    async def __aexit__(self, exc_type: type | None, exc_val: BaseException | None,
                        exc_tb: Any) -> bool:
        elapsed = time.monotonic() - self._start
        if exc_val is not None:
            self._kwargs["error"] = exc_val
        if self._response is not None:
            self._kwargs["response"] = self._response
        log_llm_call(
            self._logger, self._label,
            elapsed_sec=elapsed,
            **self._kwargs,
        )
        return False


def async_timed_llm_call(logger: Any, label: str, **kwargs: Any) -> _AsyncTimedLLMCall:
    """Async context manager that times and logs an LLM call.

    Usage::

        async with async_timed_llm_call(logger, "summarizer", model="gpt-4o") as ctx:
            response = await llm.ainvoke(messages)
            ctx.record(response)

    All ``**kwargs`` are forwarded to :func:`log_llm_call`.
    """
    return _AsyncTimedLLMCall(logger, label, **kwargs)
