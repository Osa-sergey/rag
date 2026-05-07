"""CLI entry point for parse_documents step.

Provides:
  run             — parse CSV/Markdown into structured YAML
  validate        — validate config (built-in from step_command)
  show-config     — show raw YAML config (built-in from step_command)
  extract-text    — extract text from a parsed YAML by block ID range
  extract-assets  — extract images/links from a parsed YAML
  list-ids        — list all block IDs in a parsed YAML
  check-ids       — validate block ID sequence in a parsed YAML
"""
from __future__ import annotations

from pathlib import Path

import click

from common.config import load_config
from common.step import step_command
from steps.parse_documents.schemas import ParseDocumentsConfig, ParseDocumentsOutput
from steps.parse_documents.src.pipeline import (
    run,
    extract_text_from_file,
    extract_assets_from_file,
    list_all_ids_from_file,
    check_ids_in_file,
)

# ── Standard commands: run, validate, show-config ──
_CONFIG_DIR = str(Path(__file__).resolve().parent / "conf")

cli = step_command("parse_documents", ParseDocumentsConfig, ParseDocumentsOutput, run,
                   config_dir=_CONFIG_DIR)


def _load_cfg(overrides: tuple[str, ...] = ()) -> ParseDocumentsConfig:
    """Load step config from conf/config.yaml with optional CLI overrides."""
    return load_config(_CONFIG_DIR, "config", ParseDocumentsConfig, overrides=overrides)


# ── Extra commands ────────────────────────────────────────────


@cli.command("extract-text")
@click.option("--file", "-f", required=True, help="Путь к YAML-файлу с результатами парсинга")
@click.option("--start-id", "-s", required=True, help="Начальный ID блока")
@click.option("--end-id", "-e", default=None, help="Конечный ID блока (включительно)")
@click.option("--override", "-o", multiple=True, help="Config override (key=value)")
def extract_text_cmd(file: str, start_id: str, end_id: str | None, override: tuple[str, ...]) -> None:
    """Extract Markdown text from a parsed YAML by block ID range."""
    cfg = _load_cfg(override)
    text = extract_text_from_file(file, start_id, end_id, config=cfg)
    click.echo(text)


@cli.command("extract-assets")
@click.option("--file", "-f", required=True, help="Путь к YAML-файлу с результатами парсинга")
@click.option("--output-dir", "-o", default="assets", help="Директория для images/links YAML")
def extract_assets_cmd(file: str, output_dir: str) -> None:
    """Extract images and links from a parsed YAML into separate files."""
    img_path, lnk_path = extract_assets_from_file(file, output_dir)
    click.echo(f"Images: {img_path}")
    click.echo(f"Links:  {lnk_path}")


@cli.command("list-ids")
@click.option("--file", "-f", required=True, help="Путь к YAML-файлу с результатами парсинга")
@click.option("--override", "-o", multiple=True, help="Config override (key=value)")
def list_ids_cmd(file: str, override: tuple[str, ...]) -> None:
    """List all block IDs in a parsed YAML document."""
    cfg = _load_cfg(override)
    ids = list_all_ids_from_file(file, config=cfg)
    for bid in ids:
        click.echo(bid)


@cli.command("check-ids")
@click.option("--file", "-f", required=True, help="Путь к YAML-файлу с результатами парсинга")
@click.option("--override", "-o", multiple=True, help="Config override (key=value)")
def check_ids_cmd(file: str, override: tuple[str, ...]) -> None:
    """Validate that block IDs form a sequential numbering without gaps."""
    cfg = _load_cfg(override)
    ok = check_ids_in_file(file, config=cfg)
    if ok:
        click.echo("OK — IDs are sequential")
    else:
        click.echo("FAIL — ID gaps detected", err=True)
        raise SystemExit(1)


if __name__ == "__main__":
    cli()
