"""Configuration loading — Hydra + OmegaConf → Pydantic bridge.

Flow:
  Click CLI args → Hydra compose (YAML + overrides) → OmegaConf resolve → Pydantic validate

Usage::

    from common.config import load_config

    cfg = load_config(
        config_dir="steps/run_raptor/conf",
        config_name="config",
        schema_class=RaptorConfig,
        overrides=("chunker.max_tokens=512",),
        input_file="data/articles.csv",  # Click kwarg override
    )
"""
from __future__ import annotations

from pathlib import Path
from typing import TypeVar, Type

import click
from hydra import compose, initialize_config_dir
from omegaconf import OmegaConf
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


def load_config(
    config_dir: str | Path,
    config_name: str,
    schema_class: Type[T],
    overrides: tuple[str, ...] = (),
    **click_overrides: object,
) -> T:
    """Load YAML config via Hydra, apply overrides, validate with Pydantic.

    Args:
        config_dir: Path to Hydra config directory (containing config.yaml).
        config_name: Config filename without extension (e.g. "config").
        schema_class: Pydantic model class to validate against.
        overrides: Hydra override strings from CLI (e.g. ``("key=value",)``).
        **click_overrides: Click option values; non-None values are appended as overrides.

    Returns:
        Validated Pydantic model instance.

    Raises:
        click.ClickException: On Pydantic validation failure (human-readable).
    """
    hydra_overrides = list(overrides)
    for key, value in click_overrides.items():
        if value is not None:
            str_val = str(value)
            needs_quoting = " " in str_val or any(ord(c) > 127 for c in str_val)
            if needs_quoting:
                hydra_overrides.append(f"{key}='{str_val}'")
            else:
                hydra_overrides.append(f"{key}={str_val}")

    config_dir = str(Path(config_dir).resolve())
    with initialize_config_dir(config_dir=config_dir, version_base=None):
        cfg = compose(config_name=config_name, overrides=hydra_overrides)

    raw = OmegaConf.to_container(cfg, resolve=True)
    return validate(raw, schema_class)


def validate(raw: dict, schema_class: Type[T]) -> T:
    """Validate a dict against a Pydantic schema; raise ClickException on error."""
    try:
        return schema_class.model_validate(raw)
    except ValidationError as e:
        lines = ["\n  Configuration errors:\n"]
        for err in e.errors():
            loc = ".".join(str(x) for x in err["loc"])
            msg = err["msg"]
            val = err.get("input", "?")
            lines.append(f"    {loc}: {msg} (got: {val!r})")
        raise click.ClickException("\n".join(lines))


def load_raw_config(
    config_dir: str | Path,
    config_name: str,
    overrides: tuple[str, ...] = (),
) -> str:
    """Load and return raw YAML string (for show-config command)."""
    config_dir = str(Path(config_dir).resolve())
    with initialize_config_dir(config_dir=config_dir, version_base=None):
        cfg = compose(config_name=config_name, overrides=list(overrides))
    return OmegaConf.to_yaml(cfg)
