"""Render structured block dicts back to Markdown text.

Ported from ``old_code/document_parser/text_extractor.py``, renamed to text_renderer.py.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from steps.parse_documents.interfaces import BaseTextRenderer
from steps.parse_documents.schemas import MarkdownTextRendererConfig


class MarkdownTextRenderer(BaseTextRenderer):
    """Converts structured block dicts into Markdown strings."""

    ConfigClass = MarkdownTextRendererConfig

    def __init__(self, cfg: MarkdownTextRendererConfig | None = None) -> None:
        pass

    # ── private helpers ──

    @staticmethod
    def _render_inline(node: Dict) -> str:
        text = node.get("text", "")
        if not text:
            return ""

        if node.get("type") == "link":
            href = node.get("href")
            if href:
                return f"[{text}]({href})"
            return text

        marks = node.get("marks") or []
        for mark in marks:
            mtype = mark if isinstance(mark, str) else mark.get("type") if isinstance(mark, dict) else None
            if mtype == "bold":
                text = f"**{text}**"
            elif mtype == "italic":
                text = f"*{text}*"
            elif mtype == "code":
                text = f"`{text}`"

        return text

    @staticmethod
    def _inline_text(children: List[Dict]) -> str:
        parts = []
        for c in children or []:
            if c.get("type") in {"text", "link", "image"}:
                rendered = MarkdownTextRenderer._render_inline(c)
                if rendered:
                    parts.append(rendered)
        return " ".join(parts)

    # ── BaseTextRenderer interface ──

    def render_block(self, block: Dict) -> str:
        btype = block.get("type")
        if btype == "header":
            level = block.get("level", 1)
            prefix = "#" * level
            text = self._inline_text(block.get("children", []))
            if text:
                return f"{prefix} {text}"
            return prefix

        if btype == "paragraph":
            return self._inline_text(block.get("children", []))

        if btype == "code":
            lang = block.get("lang", "")
            code = block.get("code", "")
            return f"```{lang}\n{code}\n```"

        if btype == "image":
            src = block.get("src", "")
            alt = block.get("alt", "")
            return f"![{alt}]({src})"

        if btype == "link":
            href = block.get("href", "")
            text = block.get("text", "")
            return f"[{text}]({href})"

        if btype == "table":
            rows = block.get("rows", [])
            if not rows:
                return ""
            lines = []
            for i, row in enumerate(rows):
                cells = [self._inline_text(cell) if isinstance(cell, list) else str(cell) for cell in row]
                lines.append("| " + " | ".join(cells) + " |")
                if i == 0:
                    lines.append("| " + " | ".join("---" for _ in cells) + " |")
            return "\n".join(lines)

        if btype == "list_item":
            lines = []
            for para in block.get("paragraphs", []):
                text = self._inline_text(para)
                if text:
                    lines.append(f"- {text}")
            for nested in block.get("lists", []):
                nested_text = self.render_block({"type": "list", "items": nested})
                if nested_text:
                    lines.append(nested_text)
            return "\n".join(lines)

        if btype == "list":
            lines = []
            for item in block.get("items", {}).get("items", []):
                rendered = self.render_block(item)
                if rendered:
                    lines.append(rendered)
            return "\n".join(lines)

        if btype == "blockquote":
            child_lines = []
            for child in block.get("children", []):
                rendered = self.render_block(child)
                if rendered:
                    child_lines.append(rendered)
            return "\n".join(f"> {line}" for line in "\n".join(child_lines).split("\n"))

        return ""

    def flatten_blocks(self, blocks: List[Dict]) -> List[Dict]:
        flat: List[Dict] = []

        def walk(block: Dict) -> None:
            if "id" in block:
                flat.append(block)
            btype = block.get("type")
            if btype == "list":
                for item in block.get("items", {}).get("items", []):
                    flat.append({
                        "id": str(item["id"]),
                        "type": "list_item",
                        "paragraphs": item.get("paragraphs", []),
                        "lists": item.get("lists", []),
                    })
                    for nested in item.get("lists", []):
                        walk({"type": "list", "id": nested.get("id"), "items": nested})
            elif btype == "blockquote":
                for child in block.get("children", []):
                    walk(child)

        for b in blocks:
            walk(b)
        return flat

    def extract_text_range(
        self,
        document: List[Dict],
        start_id: Optional[str] = None,
        end_id: Optional[str] = None,
    ) -> str:
        flat = self.flatten_blocks(document)
        result_parts: List[str] = []

        if end_id is None and start_id is not None:
            # When no end_id, collect the start block and all its children
            for block in flat:
                block_id = str(block.get("id", ""))
                if block_id == start_id or block_id.startswith(start_id + "."):
                    rendered = self.render_block(block)
                    if rendered and rendered.strip():
                        result_parts.append(rendered)
        else:
            collecting = start_id is None
            for block in flat:
                block_id = str(block.get("id", ""))
                if not collecting and block_id == start_id:
                    collecting = True
                if collecting:
                    rendered = self.render_block(block)
                    if rendered and rendered.strip():
                        result_parts.append(rendered)
                if collecting and block_id == end_id:
                    break

        return "\n\n".join(result_parts).strip()