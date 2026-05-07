"""Structured logging for RAG pipeline — Rich console + structlog + JSON files.

Public API:
    setup_logging()          — configure stdlib + structlog (call once at entry point)
    get_logger(name)         — get a bound structlog logger with proper naming
    get_console()            — shared Rich Console singleton
    log_stage_banner()       — visual pipeline stage separator
    log_json()               — pretty-print JSON via Rich Syntax
    set_stage_icon()         — override a stage icon at runtime
    StepNameFilter           — stdlib Filter that injects step_name into LogRecord
    log_llm_call()           — log a single LLM call (Rich panel + structured)
    timed_llm_call()         — sync context manager for timed LLM calls
    async_timed_llm_call()   — async context manager for timed LLM calls
    log_embedding_call()     — log a single embedding call
    timed_embedding_call()   — sync context manager for timed embedding calls
    async_timed_embedding_call() — async context manager for timed embedding calls

Logger naming convention:
    steps.<step_name>              — business logic of a step
    steps.<step_name>.<component>  — sub-component within a step
    common.<submodule>            — infrastructure modules

Example::

    from common.logging import get_logger

    log = get_logger("steps.run_raptor")
    log.info("chunking_started", file=path, max_tokens=256)
"""
from __future__ import annotations

from common.logging.setup import (
    StepNameFilter,
    get_console,
    get_logger,
    log_json,
    log_stage_banner,
    set_stage_icon,
    setup_logging,
)

from common.logging.llm import (
    async_timed_llm_call,
    log_llm_call,
    timed_llm_call,
)

from common.logging.embeddings import (
    async_timed_embedding_call,
    log_embedding_call,
    timed_embedding_call,
)

__all__ = [
    # setup
    "StepNameFilter",
    "get_console",
    "get_logger",
    "log_json",
    "log_stage_banner",
    "set_stage_icon",
    "setup_logging",
    # llm
    "async_timed_llm_call",
    "log_llm_call",
    "timed_llm_call",
    # embeddings
    "async_timed_embedding_call",
    "log_embedding_call",
    "timed_embedding_call",
]
