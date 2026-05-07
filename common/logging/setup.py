"""Core logging setup — structlog + Rich + JSON file output."""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any

import structlog
from rich.console import Console
from rich.logging import RichHandler
from rich.panel import Panel
from rich.syntax import Syntax

# ── Shared console singleton ──────────────────────────────────

_console: Console | None = None


def get_console() -> Console:
    """Return a shared Rich Console (stderr, for log-friendly piping)."""
    global _console
    if _console is None:
        _console = Console(stderr=True, force_terminal=True)
    return _console


# ── Step name filter ──────────────────────────────────────────

class StepNameFilter(logging.Filter):
    """Inject step_name into every log record.

    If the logger name starts with ``steps.``, the step name is extracted
    and stored in ``record.step_name``. Otherwise ``step_name`` is empty.

    This allows formatters and structured JSON output to include the step
    identifier without manual binding on every call.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name.startswith("steps."):
            parts = record.name.split(".")
            record.step_name = parts[1] if len(parts) >= 2 else ""  # type: ignore[attr-defined]
        else:
            record.step_name = ""  # type: ignore[attr-defined]
        return True


# ── Noisy third-party loggers ─────────────────────────────────

_NOISY_LOGGERS = (
    "httpx",
    "httpcore",
    "urllib3",
    "openai",
    "langchain",
    "langchain_core",
    "langsmith",
    "neo4j",
    "qdrant_client",
    "dependency_injector",
)


# ── setup_logging ─────────────────────────────────────────────

def setup_logging(
    level: str = "INFO",
    log_file: str | None = None,
    *,
    quiet_third_party: bool = True,
) -> None:
    """Configure stdlib logging + structlog.

    Console → RichHandler (colorful, human-readable)
    File    → JSON lines via structlog (structured, machine-readable)

    Args:
        level:               Log level name (DEBUG / INFO / WARNING / ERROR).
        log_file:            Path to JSON log file. ``None`` = console only.
        quiet_third_party:   Suppress noisy library loggers to WARNING.
    """
    numeric_level = getattr(logging, level.upper(), logging.INFO)

    # ── stdlib handlers ───────────────────────────────────
    handlers: list[logging.Handler] = []

    # Console handler (Rich)
    rich_handler = RichHandler(
        console=get_console(),
        show_path=False,
        show_time=True,
        rich_tracebacks=True,
        tracebacks_show_locals=False,
        markup=True,
    )
    rich_handler.setLevel(numeric_level)
    handlers.append(rich_handler)

    # File handler (JSON lines)
    if log_file:
        file_path = Path(log_file)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(numeric_level)
        file_handler.setFormatter(logging.Formatter("%(message)s"))
        handlers.append(file_handler)

    # Reset root logger
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(numeric_level)

    # Attach StepNameFilter to all handlers
    step_filter = StepNameFilter()
    for h in handlers:
        h.addFilter(step_filter)
        root.addHandler(h)

    # Quiet noisy third-party loggers
    if quiet_third_party:
        for name in _NOISY_LOGGERS:
            logging.getLogger(name).setLevel(logging.WARNING)

    # ── structlog config ─────────────────────────────────

    def _inject_step_name(logger_obj: Any, method_name: str, event_dict: dict) -> dict:
        """Pull step_name from the stdlib LogRecord (set by StepNameFilter)."""
        record = event_dict.get("_record")
        if record and hasattr(record, "step_name") and record.step_name:
            event_dict["step_name"] = record.step_name
        return event_dict

    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    foreign_chain = [
        *shared_processors,
        _inject_step_name,
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    # Attach structlog formatter to file handler for JSON output
    if log_file and len(handlers) > 1:
        json_formatter = structlog.stdlib.ProcessorFormatter(
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.JSONRenderer(),
            ],
            foreign_pre_chain=foreign_chain,
        )
        handlers[1].setFormatter(json_formatter)

    # Attach structlog formatter to Rich handler so structlog loggers work
    rich_formatter = structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.dev.ConsoleRenderer(colors=False),
        ],
        foreign_pre_chain=foreign_chain,
    )
    rich_handler.setFormatter(rich_formatter)


# ── get_logger ────────────────────────────────────────────────

def get_logger(name: str, **kwargs: Any) -> Any:
    """Return a structlog BoundLogger with the given name.

    Naming convention:
        steps.<step_name>              — step business logic
        steps.<step_name>.<component>  — sub-component within a step
        common.<submodule>            — infrastructure

    Example::

        log = get_logger("steps.run_raptor")
        log.info("chunking_started", file=path, max_tokens=256)

        log = get_logger("steps.run_raptor.chunker")
        log.debug("chunk_created", idx=i, tokens=len(tokens))
    """
    return structlog.get_logger(name).bind(**kwargs)


# ── Visual helpers ────────────────────────────────────────────

_STAGE_ICONS: dict[str, str] = {}

_DEFAULT_ICONS: dict[str, str] = {
    "PARSE": "\U0001f4c4",
    "CHUNK": "\u2702\ufe0f",
    "EMBED": "\U0001f9e9",
    "CLUSTER": "\U0001f517",
    "SUMMARIZE": "\U0001f4dd",
    "CONCEPT": "\U0001f4a1",
    "KEYWORD": "\U0001f511",
    "STORE": "\U0001f4be",
    "SEARCH": "\U0001f50d",
    "TOPIC": "\U0001f3af",
    "VALIDATE": "\u2705",
    "EXTRACT": "\u26cf\ufe0f",
    "REFINE": "\U0001fa84",
    "BUILD": "\U0001f3d7\ufe0f",
    "LOAD": "\U0001f4e4",
}


def _load_icons(overrides: dict[str, str] | None = None) -> dict[str, str]:
    """Load stage icons from YAML config, merge with defaults and overrides.

    Priority (highest wins): ``overrides`` dict → YAML file → ``_DEFAULT_ICONS``.
    """
    import yaml

    icons = dict(_DEFAULT_ICONS)

    # Load from YAML if it exists
    _conf_path = Path(__file__).parent / "conf" / "icons.yaml"
    if _conf_path.exists():
        with open(_conf_path, encoding="utf-8") as f:
            yaml_icons = yaml.safe_load(f)
        if isinstance(yaml_icons, dict):
            icons.update(yaml_icons)

    # Apply programmatic overrides (highest priority)
    if overrides:
        icons.update(overrides)

    return icons


def set_stage_icon(stage: str, icon: str) -> None:
    """Override a single stage icon at runtime.

    Example::

        from common.logging import set_stage_icon
        set_stage_icon("CHUNK", "🔧")
    """
    global _STAGE_ICONS
    if not _STAGE_ICONS:
        _STAGE_ICONS = _load_icons()
    _STAGE_ICONS[stage] = icon


def _ensure_icons_loaded() -> dict[str, str]:
    """Lazy-load icons on first access."""
    global _STAGE_ICONS
    if not _STAGE_ICONS:
        _STAGE_ICONS = _load_icons()
    return _STAGE_ICONS


def log_stage_banner(
    stage_name: str,
    details: str = "",
) -> None:
    """Print a Rich rule as a visual stage separator.

    Example output::

        ━━━━━━━━━━━━ EMBED (max_tokens=256) ━━━━━━━━━━━━
    """
    console = get_console()
    icons = _ensure_icons_loaded()
    icon = icons.get(stage_name, "\u25b8")
    label = f"[bold bright_cyan]{icon} {stage_name}[/bold bright_cyan]"
    if details:
        label += f" [dim]({details})[/dim]"
    console.rule(label, style="bright_cyan")


def log_json(
    title: str,
    data: dict,
) -> None:
    """Pretty-print a JSON object using Rich Syntax highlighting."""
    console = get_console()
    json_str = json.dumps(data, ensure_ascii=False, indent=2)
    syntax = Syntax(json_str, "json", theme="monokai", line_numbers=False)
    console.print(Panel(
        syntax,
        title=f"[bold magenta]{title}[/bold magenta]",
        border_style="magenta",
        width=min(console.width, 100),
    ))
