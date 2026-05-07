"""Orchestration logic for parse_documents step.

``run()`` is the entry point called by ``step_command()``.
Helper functions power the extra CLI commands.
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import yaml

from common.logging import get_logger
from steps.parse_documents.schemas import ParseDocumentsConfig, ParseDocumentsOutput
from steps.parse_documents.src import links_extractor
from steps.parse_documents.containers import ParseDocumentsContainer
from steps.parse_documents.interfaces import BaseStructurizer

log = get_logger("steps.parse_documents")


# ── YAML I/O ──


def load_yaml(path: Path) -> dict:
    """Load a parsed YAML file into a dict."""
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


# ── Input format detection ──


def _resolve_input_format(config: ParseDocumentsConfig) -> str:
    fmt = config.input_format
    if fmt != "auto":
        return fmt

    if not config.input_file:
        raise ValueError("input_file is required when input_format is 'auto'")

    ext = Path(config.input_file).suffix.lower()
    if ext == ".csv":
        return "csv"
    if ext in (".md", ".markdown"):
        return "md"
    raise ValueError(f"Cannot auto-detect format from extension '{ext}'. Set input_format explicitly.")


# ── Text renderer resolution ──


def _get_text_renderer(config: ParseDocumentsConfig | None = None):
    """Resolve text renderer via DI container.

    Args:
        config: Step config with ``text_renderer._class_`` override.
                If None, loads config from ``conf/config.yaml``.
    """
    if config is None:
        config = _load_default_config()
    container = ParseDocumentsContainer(config=config)
    return container.text_renderer()


def _load_default_config() -> ParseDocumentsConfig:
    """Load config from the step's conf/ directory (same as CLI ``run``)."""
    from common.config import load_config

    config_dir = str(Path(__file__).resolve().parent.parent / "conf")
    return load_config(config_dir, "config", ParseDocumentsConfig)


# ── ID sequence validation ──


def _check_id_sequence(document: list[dict], config: ParseDocumentsConfig | None = None) -> bool:
    renderer = _get_text_renderer(config)
    flat = renderer.flatten_blocks(document)
    last_seen: dict[str, int] = {}

    for block in flat:
        block_id = str(block.get("id", ""))
        if not block_id:
            continue

        parts = block_id.split(".")
        if len(parts) < 2:
            continue

        parent_prefix = ".".join(parts[:-1])
        child_num = int(parts[-1])

        if parent_prefix in last_seen:
            expected = last_seen[parent_prefix] + 1
            if child_num != expected:
                log.warning("id_gap", block_id=block_id, expected=expected, got=child_num)
                return False

        last_seen[parent_prefix] = child_num

    return True


# ── Main entry point ──


def run(config: ParseDocumentsConfig) -> ParseDocumentsOutput:
    fmt = _resolve_input_format(config)
    input_path = Path(config.input_file) if config.input_file else None
    output_dir = Path(config.output_dir)

    if not input_path or not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    # Resolve implementations via DI container
    container = ParseDocumentsContainer(config=config)
    structurizer = container.structurizer()

    files: list[str] = []
    total_images = 0
    total_links = 0

    if fmt == "csv":
        for result, yaml_path in structurizer.parse_csv(
            csv_path=input_path,
            html_column=config.html_column,
            output_dir=output_dir,
        ):
            files.append(str(yaml_path))
            assets_dir = Path(config.assets_dir) if config.assets_dir else None
            if assets_dir:
                img_path, lnk_path = links_extractor.process_yaml_file(yaml_path, assets_dir)
                img_data = load_yaml(img_path)
                lnk_data = load_yaml(lnk_path)
                total_images += len(img_data) if isinstance(img_data, list) else 0
                total_links += len(lnk_data) if isinstance(lnk_data, list) else 0

    elif fmt == "md":
        result, yaml_path = structurizer.parse_md(md_path=input_path, output_dir=output_dir)
        files.append(str(yaml_path))
        assets_dir = Path(config.assets_dir) if config.assets_dir else None
        if assets_dir:
            img_path, lnk_path = links_extractor.process_yaml_file(yaml_path, assets_dir)
            img_data = load_yaml(img_path)
            lnk_data = load_yaml(lnk_path)
            total_images += len(img_data) if isinstance(img_data, list) else 0
            total_links += len(lnk_data) if isinstance(lnk_data, list) else 0

    else:
        raise ValueError(f"Unsupported input_format: {fmt}")

    log.info("step_completed", format=fmt, file_count=len(files), images=total_images, links=total_links)

    return ParseDocumentsOutput(
        step_name="parse_documents",
        output_dir=str(output_dir),
        file_count=len(files),
        files=files,
        assets_dir=config.assets_dir,
        images_count=total_images,
        links_count=total_links,
    )


# ── Functional API (with BaseStructurizer injection) ──


def process_csv(
    structurizer: BaseStructurizer,
    csv_path: Path,
    html_column: str = "content_html",
    output_dir: Path = Path("parsed_yaml"),
) -> Iterator[tuple[dict, Path]]:
    """Parse CSV with HTML column → structured YAML files.

    Delegates to the provided structurizer implementation.
    """
    yield from structurizer.parse_csv(csv_path, html_column, output_dir)


def process_md_file(
    structurizer: BaseStructurizer,
    md_path: Path,
    output_dir: Path = Path("parsed_yaml"),
) -> tuple[dict, Path]:
    """Parse Markdown file → structured YAML file.

    Delegates to the provided structurizer implementation.
    """
    return structurizer.parse_md(md_path, output_dir)


# ── Helpers for extra CLI commands ──


def extract_text_from_file(
    yaml_path: str | Path,
    start_id: str,
    end_id: str | None = None,
    config: ParseDocumentsConfig | None = None,
) -> str:
    data = load_yaml(Path(yaml_path))
    renderer = _get_text_renderer(config)
    return renderer.extract_text_range(data["document"], start_id, end_id)


def extract_assets_from_file(yaml_path: str | Path, output_dir: str | Path = "assets") -> tuple[Path, Path]:
    return links_extractor.process_yaml_file(Path(yaml_path), Path(output_dir))


def list_all_ids_from_file(
    yaml_path: str | Path,
    config: ParseDocumentsConfig | None = None,
) -> list[str]:
    data = load_yaml(Path(yaml_path))
    renderer = _get_text_renderer(config)
    flat = renderer.flatten_blocks(data["document"])
    return [str(b["id"]) for b in flat if "id" in b]


def check_ids_in_file(
    yaml_path: str | Path,
    config: ParseDocumentsConfig | None = None,
) -> bool:
    data = load_yaml(Path(yaml_path))
    return _check_id_sequence(data["document"], config)
