"""Pydantic configuration schemas for parse_documents step."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import Field, field_validator

from common.impl._base import _AdapterConfig
from common.step import StepConfig, StepOutput
from steps.parse_documents.interfaces import BaseStructurizer, BaseTextRenderer


class StructurizerConfig(_AdapterConfig):
    """Config for structurizer adapter. Supports class_ override."""

    _adapter_dotted = "steps.parse_documents.src.impl.structurizer.ArticleStructurizer"
    _base_class = BaseStructurizer


class MarkdownTextRendererConfig(_AdapterConfig):
    """Config for text renderer adapter. Supports class_ override."""

    _adapter_dotted = "steps.parse_documents.src.impl.text_renderer.MarkdownTextRenderer"
    _base_class = BaseTextRenderer


class ParseDocumentsConfig(StepConfig):
    """Configuration for parse_documents step.

    Converts HTML/Markdown documents into structured YAML with
    hierarchical block IDs.
    """

    input_file: Optional[str] = Field(
        None, description="Входной файл (CSV или Markdown)"
    )
    input_format: Literal["auto", "csv", "md"] = Field(
        "auto", description="Формат входа (auto — по расширению файла)"
    )
    output_dir: str = Field(
        "parsed_yaml", description="Директория для выходных YAML-файлов"
    )
    html_column: str = Field(
        "content_html", description="Имя колонки с HTML-контентом в CSV"
    )
    assets_dir: str = Field(
        "assets", description="Директория для извлечённых images/links YAML"
    )

    # Adapter configs — resolved via class_
    structurizer: StructurizerConfig = Field(
        default_factory=StructurizerConfig,
        description="Structurizer adapter config (class_ + params)"
    )
    text_renderer: MarkdownTextRendererConfig = Field(
        default_factory=MarkdownTextRendererConfig,
        description="Text renderer adapter config (class_ + params)"
    )

    @field_validator("input_file", mode="before")
    @classmethod
    def _coerce_to_str(cls, v):
        """Hydra parses numeric CLI values as int; coerce to str."""
        if v is not None:
            return str(v)
        return v


class ParseDocumentsOutput(StepOutput):
    """Output of parse_documents step."""

    output_dir: str = ""
    file_count: int = 0
    files: list[str] = []
    assets_dir: str = ""
    images_count: int = 0
    links_count: int = 0
