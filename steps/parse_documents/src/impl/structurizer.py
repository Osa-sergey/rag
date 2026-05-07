"""HTML/Markdown → structured block dicts with hierarchical dotted IDs.

Ported from ``old_code/document_parser/structurizer.py``.
"""
from __future__ import annotations

import csv as csv_mod
from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import yaml
from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode
from markdownify import markdownify as md_convert

from common.logging import get_logger
from steps.parse_documents.interfaces import BaseStructurizer
from steps.parse_documents.schemas import StructurizerConfig

log = get_logger("steps.parse_documents.structurizer")

TERMINAL_INLINE = {"link", "image", "code_inline"}

INLINE_MARKS = {
    "strong": "bold",
    "em": "italic",
    "del": "strikethrough",
    "code_inline": "code",
}


class ArticleStructurizer(BaseStructurizer):
    """Stateful parser: walks a markdown-it AST and produces a flat list
    of block dicts with dotted-notation IDs (e.g. ``1``, ``1.1``, ``1.2.3``).

    ID assignment follows the original ArticleParser logic:
    - Headers push onto the section_stack and stay there
    - Non-header blocks get level = last_header_level + 1, so they
      are children of the last header and don't pop it
    - List items inherit the list's block_id as path prefix
    """

    ConfigClass = StructurizerConfig

    def __init__(self, cfg: StructurizerConfig | None = None) -> None:
        self.section_stack: list[dict] = []  # [{"level": int, "index": int}, ...]
        self.counters: dict[str, int] = defaultdict(int)
        self.blocks: list[dict] = []

    # ── BaseStructurizer interface ──

    def html_to_ast(self, html: str) -> SyntaxTreeNode:
        markdown = md_convert(html, heading_style="ATX", strip=["script", "style"])
        mdit = MarkdownIt()
        return SyntaxTreeNode(mdit.parse(markdown))

    def md_to_ast(self, md_content: str) -> SyntaxTreeNode:
        mdit = MarkdownIt()
        return SyntaxTreeNode(mdit.parse(md_content))

    def parse(self, ast_nodes: list) -> list[dict]:
        self.section_stack = []
        self.counters = defaultdict(int)
        self.blocks = []

        for node in ast_nodes:
            match node.type:
                case "heading":
                    self.handle_heading(node)
                case "paragraph":
                    self.handle_paragraph(node)
                case "bullet_list" | "ordered_list":
                    self.handle_list(node)
                case "fence" | "code_block":
                    self.handle_code(node)
                case "blockquote":
                    self.handle_blockquote(node)
                case "image":
                    self.handle_image(node)
                case "link":
                    self.handle_link(node)

        return self.blocks

    # ── ID generation ──

    def _next_id(self, level: int) -> str:
        """Generate hierarchical dotted ID based on current section stack.

        Headers stay on the stack; non-header blocks are one level deeper
        than the last header, so they become children without popping it.
        """
        # Pop levels >= current (for headers at same or higher level)
        while self.section_stack and self.section_stack[-1]["level"] >= level:
            self.section_stack.pop()

        # Build parent path from stack
        parent_path = [s["index"] for s in self.section_stack] if self.section_stack else []
        parent_key = ".".join(map(str, parent_path))
        self.counters[parent_key] += 1
        index = self.counters[parent_key]

        return ".".join(map(str, parent_path + [index])) if parent_path else str(index)

    # ── Text extraction ──

    def extract_text(self, node: SyntaxTreeNode) -> str:
        if node.type == "text":
            return node.content or ""
        return "".join(self.extract_text(c) for c in node.children or [])

    # ── Inline helpers ──

    def walk_inline(self, node: SyntaxTreeNode):
        if node.type in TERMINAL_INLINE:
            yield node
            return
        if node.children:
            for child in node.children:
                yield from self.walk_inline(child)

    def parse_inlines(self, node, marks=None, result=None):
        """Recursively parse inline AST nodes, preserving marks and order."""
        if node is None:
            return []
        if result is None:
            result = []
        if marks is None:
            marks = []

        new_marks = marks
        if node.type in INLINE_MARKS:
            new_marks = marks + [INLINE_MARKS[node.type]]

        # text node
        if node.type == "text" and node.content.strip():
            order = len(result) + 1
            block = {
                "type": "text",
                "order": order,
                "text": node.content,
            }
            if new_marks:
                block["marks"] = new_marks
            result.append(block)

        # link — terminal inline
        elif node.type == "link":
            order = len(result) + 1
            block = {
                "type": "link",
                "order": order,
                "href": node.attrs.get("href"),
                "text": self.extract_text(node),
            }
            if marks:
                block["marks"] = marks
            result.append(block)

        # image — terminal inline
        elif node.type == "image":
            order = len(result) + 1
            block = {
                "type": "image",
                "order": order,
                "src": node.attrs.get("src"),
                "alt": node.attrs.get("alt", ""),
            }
            if marks:
                block["marks"] = marks
            result.append(block)

        # code_inline — terminal inline
        elif node.type == "code_inline":
            order = len(result) + 1
            block = {
                "type": "text",
                "order": order,
                "text": node.content,
                "marks": new_marks + ["code"] if new_marks else ["code"],
            }
            result.append(block)

        # recurse into children
        for child in node.children or []:
            self.parse_inlines(child, new_marks, result)

        return result

    # ── Block handlers ──

    def handle_heading(self, node: SyntaxTreeNode) -> None:
        level = int(node.tag[1])  # e.g. "h1" -> 1
        block_id = self._next_id(level)

        # Parse inline content from first child
        inline = node.children[0] if node.children else None
        children = self.parse_inlines(inline) if inline else []

        self.blocks.append({"id": block_id, "type": "header", "level": level, "children": children})

        # Push header onto stack — it stays and affects subsequent block IDs
        self.section_stack.append({"level": level, "index": int(block_id.split(".")[-1])})

    def handle_paragraph(self, node: SyntaxTreeNode) -> None:
        # Paragraphs are one level deeper than the last header
        level = self.section_stack[-1]["level"] + 1 if self.section_stack else 1
        block_id = self._next_id(level)

        inline = node.children[0] if node.children else None
        children = self.parse_inlines(inline) if inline else []

        self.blocks.append({"id": block_id, "type": "paragraph", "children": children})

    def handle_list(self, node: SyntaxTreeNode) -> None:
        # Lists are one level deeper than the last header
        level = self.section_stack[-1]["level"] + 1 if self.section_stack else 1
        block_id = self._next_id(level)

        # Pass the list's block_id as path prefix for item IDs
        path = [int(x) for x in block_id.split(".")]
        parsed_list = self.parse_list(node, path)

        self.blocks.append({"id": block_id, "type": "list", "items": parsed_list})

    def parse_list(self, node: SyntaxTreeNode, path: list[int]) -> dict:
        """Parse list items with hierarchical IDs based on path prefix.

        Returns ``{"type": "bullet_list"|"ordered_list", "items": [...]}``.
        """
        items = []
        for idx, item in enumerate(node.children or [], 1):
            if item.type != "list_item":
                continue

            item_path = path + [idx]
            paragraphs = []
            nested_lists = []

            for child in item.children or []:
                match child.type:
                    case "paragraph":
                        inline = child.children[0] if child.children else None
                        paragraphs.append(self.parse_inlines(inline) if inline else [])
                    case "bullet_list" | "ordered_list":
                        nested_lists.append(self.parse_list(child, item_path))

            items.append({
                "id": ".".join(map(str, item_path)),
                "paragraphs": paragraphs,
                "lists": nested_lists,
            })

        return {"type": node.type, "items": items}

    def handle_code(self, node: SyntaxTreeNode) -> None:
        level = self.section_stack[-1]["level"] + 1 if self.section_stack else 1
        block_id = self._next_id(level)
        lang = node.info.strip() if node.info else ""
        self.blocks.append({"id": block_id, "type": "code", "lang": lang, "code": node.content})

    def handle_blockquote(self, node: SyntaxTreeNode) -> None:
        level = self.section_stack[-1]["level"] + 1 if self.section_stack else 1
        block_id = self._next_id(level)
        children = []
        for child in node.children or []:
            match child.type:
                case "paragraph":
                    inline = child.children[0] if child.children else None
                    children.append({
                        "type": "paragraph",
                        "children": self.parse_inlines(inline) if inline else []
                    })
                case "heading":
                    inline = child.children[0] if child.children else None
                    children.append({
                        "type": "header",
                        "level": int(child.tag[1]),
                        "children": self.parse_inlines(inline) if inline else []
                    })
                case "bullet_list" | "ordered_list":
                    children.append(self.parse_list(child, []))
                case "code" | "fence":
                    children.append({
                        "type": "code",
                        "lang": getattr(child, "info", None),
                        "code": getattr(child, "content", None)
                    })
        self.blocks.append({"id": block_id, "type": "blockquote", "children": children})

    def handle_image(self, node: SyntaxTreeNode) -> None:
        level = self.section_stack[-1]["level"] + 1 if self.section_stack else 1
        block_id = self._next_id(level)
        self.blocks.append({"id": block_id, "type": "image", "src": node.attrs.get("src", ""), "alt": node.attrs.get("alt", "")})

    def handle_link(self, node: SyntaxTreeNode) -> None:
        level = self.section_stack[-1]["level"] + 1 if self.section_stack else 1
        block_id = self._next_id(level)
        self.blocks.append({"id": block_id, "type": "link", "href": node.attrs.get("href", ""), "text": self.extract_text(node)})

    # ── High-level file operations ──

    def parse_csv(
        self, csv_path: Path, html_column: str = "content_html", output_dir: Path = Path("parsed_yaml")
    ) -> Iterator[tuple[dict, Path]]:
        """Parse CSV with HTML column -> structured YAML files."""
        output_dir.mkdir(exist_ok=True, parents=True)

        with csv_path.open("r", encoding="utf-8") as f:
            reader = csv_mod.DictReader(f)
            for row_num, row in enumerate(reader, 1):
                html = row.get(html_column, "")
                if not html or not html.strip():
                    log.warning("csv_empty_row", row=row_num)
                    continue

                article_id = row.get("id", str(row_num))
                ast = self.html_to_ast(html)
                structured = self.parse(ast.children)

                parsed_at = datetime.now(timezone.utc).isoformat()
                timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
                filename = output_dir / f"{article_id}_{timestamp}.yaml"

                result = {"article_id": article_id, "parsed_at": parsed_at, "document": structured}

                with filename.open("w", encoding="utf-8") as yf:
                    yaml.dump(result, yf, allow_unicode=True, sort_keys=False)

                log.info("csv_row_parsed", row=row_num, article_id=article_id, output=str(filename), blocks=len(structured))
                yield result, filename

    def parse_md(self, md_path: Path, output_dir: Path = Path("parsed_yaml")) -> tuple[dict, Path]:
        """Parse Markdown file -> structured YAML file."""
        output_dir.mkdir(exist_ok=True, parents=True)
        content = md_path.read_text(encoding="utf-8")

        ast = self.md_to_ast(content)
        structured = self.parse(ast.children)

        parsed_at = datetime.now(timezone.utc).isoformat()
        file_stem = md_path.stem
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = output_dir / f"{file_stem}_{timestamp}.yaml"

        result = {"article_id": file_stem, "parsed_at": parsed_at, "document": structured}

        with filename.open("w", encoding="utf-8") as yf:
            yaml.dump(result, yf, allow_unicode=True, sort_keys=False)

        log.info("md_parsed", file=str(md_path), output=str(filename), blocks=len(structured))
        return result, filename