"""Local ABCs for parse_documents step."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from pathlib import Path

from markdown_it.tree import SyntaxTreeNode


class BaseStructurizer(ABC):
    """Contract for converting HTML/Markdown into structured block dicts."""

    @abstractmethod
    def html_to_ast(self, html: str) -> SyntaxTreeNode:
        """Convert raw HTML to a markdown-it AST."""
        ...

    @abstractmethod
    def md_to_ast(self, md_content: str) -> SyntaxTreeNode:
        """Convert raw Markdown to a markdown-it AST."""
        ...

    @abstractmethod
    def parse(self, ast_nodes: list) -> list[dict]:
        """Walk AST nodes and produce a flat list of block dicts with dotted IDs."""
        ...

    @abstractmethod
    def parse_csv(
        self, csv_path: Path, html_column: str = "content_html", output_dir: Path = Path("parsed_yaml")
    ) -> Iterator[tuple[dict, Path]]:
        """Parse CSV with HTML column → structured YAML files.

        Yields (result_dict, yaml_path) for each row.
        """
        ...

    @abstractmethod
    def parse_md(self, md_path: Path, output_dir: Path = Path("parsed_yaml")) -> tuple[dict, Path]:
        """Parse Markdown file → structured YAML file.

        Returns (result_dict, yaml_path).
        """
        ...


class BaseTextRenderer(ABC):
    """Contract for rendering block dicts back to Markdown text."""

    @abstractmethod
    def render_block(self, block: dict) -> str:
        """Render a single block dict to Markdown text."""
        ...

    @abstractmethod
    def flatten_blocks(self, blocks: list[dict]) -> list[dict]:
        """Depth-first flattening: extract list_items from lists, children from blockquotes."""
        ...

    @abstractmethod
    def extract_text_range(
        self, blocks: list[dict], start_id: str, end_id: str | None = None
    ) -> str:
        """Extract Markdown text for blocks from start_id to end_id (inclusive)."""
        ...
