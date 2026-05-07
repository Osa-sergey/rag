"""Base step abstractions — the contract every step must follow.

A **step** is a self-contained processing unit with:
- Pydantic config schema (``StepConfig``)
- Pydantic output schema (``StepOutput``)
- A ``run()`` entry point
- CLI registration via Click
- DI container wiring (optional — for steps with external dependencies)

Two kinds of interfaces:
1. **Local** (step-specific) — defined inside the step module
2. **Shared** (cross-step) — defined in ``common.interfaces`` (e.g. BaseGraphStore)

Usage::

    from common.step import StepConfig, StepOutput, step_command

    class MyStepConfig(StepConfig):
        input_file: str
        max_tokens: int = 512

    class MyStepOutput(StepOutput):
        file_count: int
        output_dir: str

    def run(config: MyStepConfig) -> MyStepOutput:
        ...

    # In __main__.py:
    cli = step_command("my_step", MyStepConfig, MyStepOutput, run)
"""
from __future__ import annotations

from pathlib import Path
from typing import Type, Callable

import click
from pydantic import BaseModel, Field

from common.config import load_config, load_raw_config


# ─── Base Schemas ─────────────────────────────────────────────

class StepConfig(BaseModel):
    """Base config for every step. All steps share these fields.

    Subclass this to define step-specific configuration:
    ::
        class RaptorConfig(StepConfig):
            input_file: str
            max_tree_levels: int = 3
    """

    log_level: str = Field("INFO", description="Logging level")
    log_file: str | None = Field(None, description="Log file path (None = console only)")

    model_config = {"extra": "allow"}


class StepOutput(BaseModel):
    """Base output for every step. All steps share these fields.

    Subclass this to define step-specific outputs:
    ::
        class RaptorOutput(StepOutput):
            chunks_count: int
            concepts_count: int
    """

    step_name: str = ""
    status: str = "ok"
    duration_sec: float = 0.0


# ─── Common CLI Commands ──────────────────────────────────────

def add_common_commands(
    group: click.Group,
    config_dir: str | Path,
    config_name: str,
    schema_class: Type[BaseModel],
) -> None:
    """Register ``validate`` and ``show-config`` commands on a Click group.

    These are the same for every step — they validate the YAML config
    and display the resolved config respectively.
    """

    @group.command("validate")
    @click.option("--override", "-o", multiple=True, help="Hydra override (key=value)")
    def validate_cmd(override: tuple[str, ...]) -> None:
        cfg = load_config(config_dir, config_name, schema_class, overrides=override)
        click.echo("  Configuration is valid!\n")
        click.echo(cfg.model_dump_json(indent=2))

    @group.command("show-config")
    @click.option("--override", "-o", multiple=True, help="Hydra override (key=value)")
    def show_config_cmd(override: tuple[str, ...]) -> None:
        yaml_str = load_raw_config(config_dir, config_name, overrides=override)
        click.echo(yaml_str)


# ─── Step CLI Factory ─────────────────────────────────────────

def step_command(
    step_name: str,
    config_class: Type[StepConfig],
    output_class: Type[StepOutput],
    run_fn: Callable[[StepConfig], StepOutput],
    config_dir: str | Path | None = None,
    config_name: str = "config",
) -> click.Group:
    """Create a Click CLI group for a step with standard commands.

    Generates:
    - ``run`` — execute the step
    - ``validate`` — validate configuration
    - ``show-config`` — display resolved config

    Args:
        step_name: Display name for the CLI group.
        config_class: Pydantic config model (subclass of StepConfig).
        output_class: Pydantic output model (subclass of StepOutput).
        run_fn: The step's run function ``(config) -> output``.
        config_dir: Hydra config directory. Defaults to ``<step_module>/conf/``.
        config_name: Hydra config filename (without extension).

    Returns:
        Click group ready for ``if __name__ == "__main__": cli()``.
    """
    if config_dir is None:
        # Default: look for conf/ next to the calling module
        import inspect
        caller = inspect.stack()[1].filename
        config_dir = str(Path(caller).parent / "conf")

    @click.group()
    @click.option("--verbose", "-v", is_flag=True, help="Verbose output (DEBUG)")
    def cli(verbose: bool) -> None:
        """{step_name}"""
        cli.verbose = verbose

    # ── validate / show-config ────────────────────────────
    add_common_commands(cli, config_dir, config_name, config_class)

    # ── run ───────────────────────────────────────────────
    @cli.command("run")
    @click.option("--override", "-o", multiple=True, help="Hydra override (key=value)")
    def run_cmd(override: tuple[str, ...]) -> None:
        """Run the step with current configuration."""
        import time

        cfg = load_config(config_dir, config_name, config_class, overrides=override)
        level = "DEBUG" if getattr(cli, "verbose", False) else cfg.log_level

        from common.logging import setup_logging
        setup_logging(level=level, log_file=cfg.log_file)

        t0 = time.time()
        result = run_fn(cfg)
        elapsed = time.time() - t0

        result.step_name = step_name
        result.duration_sec = round(elapsed, 2)
        click.echo(result.model_dump_json(indent=2))

    return cli


# ─── DI Container Helper ──────────────────────────────────────

def create_container(config: StepConfig, container_class):
    """Create and wire a DI container from a validated config.

    Args:
        config: Validated Pydantic config.
        container_class: DeclarativeContainer subclass with ``config`` provider.

    Returns:
        Wired container instance.
    """
    import inspect
    caller_module = inspect.stack()[1].module

    container = container_class(config=config)
    container.wire(modules=[caller_module])
    return container
