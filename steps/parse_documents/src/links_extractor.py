"""Extract images and links from structured document blocks.

Ported from ``old_code/document_parser/links_extractor.py``.
No ABC — pure traversal functions.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Tuple

import yaml

from common.logging import get_logger

log = get_logger("steps.parse_documents.links_extractor")


def collect_from_inlines(inlines, block_id, images, links):
    for item in inlines or []:
        if item["type"] == "image":
            images.append({"block_id": block_id, "order": item["order"], "src": item["src"]})
        elif item["type"] == "link":
            links.append({"block_id": block_id, "order": item["order"], "href": item["href"], "text": item.get("text", "")})


def collect_from_list(list_node, images, links):
    for item in list_node.get("items", []):
        item_id = item["id"]
        for paragraph in item.get("paragraphs", []):
            collect_from_inlines(paragraph, item_id, images, links)
        for nested in item.get("lists", []):
            collect_from_list(nested, images, links)


def collect_from_blockquote(blockquote, parent_id, images, links):
    for child in blockquote.get("children", []):
        ctype = child["type"]
        if ctype in {"paragraph", "header"}:
            collect_from_inlines(child.get("children"), parent_id, images, links)
        elif ctype in {"bullet_list", "ordered_list"}:
            collect_from_list(child, images, links)


def collect_assets(document) -> Tuple[List[Dict], List[Dict]]:
    images: list[dict] = []
    links: list[dict] = []

    for block in document:
        btype = block.get("type")
        block_id = block.get("id", "")

        if btype in ("header", "paragraph"):
            collect_from_inlines(block.get("children"), block_id, images, links)
        elif btype == "list":
            collect_from_list(block.get("items", {}), images, links)
        elif btype == "blockquote":
            collect_from_blockquote(block, block_id, images, links)
        elif btype == "image":
            images.append({"block_id": block_id, "src": block.get("src", "")})
        elif btype == "link":
            links.append({"block_id": block_id, "href": block.get("href", ""), "text": block.get("text", "")})

    return images, links


def process_yaml_file(yaml_path: Path, output_dir: Path) -> Tuple[Path, Path]:
    output_dir.mkdir(exist_ok=True, parents=True)

    with yaml_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    article_id = data.get("article_id", yaml_path.stem)
    document = data.get("document", [])

    images, links = collect_assets(document)

    images_path = output_dir / f"{article_id}_images.yaml"
    links_path = output_dir / f"{article_id}_links.yaml"

    with images_path.open("w", encoding="utf-8") as f:
        yaml.dump(images, f, allow_unicode=True, sort_keys=False)

    with links_path.open("w", encoding="utf-8") as f:
        yaml.dump(links, f, allow_unicode=True, sort_keys=False)

    log.info("assets_extracted", article_id=article_id, images=len(images), links=len(links))
    return images_path, links_path
