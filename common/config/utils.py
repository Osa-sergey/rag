"""Configuration utilities — Pydantic ↔ OmegaConf conversion.

Used by DI containers to convert Pydantic submodels back to DictConfig
for components that expect OmegaConf's ``cfg.get()`` API.
"""
from __future__ import annotations

from omegaconf import OmegaConf, DictConfig
from pydantic import BaseModel


def to_dictconfig(obj) -> DictConfig:
    """Convert a Pydantic model, dict, or DictConfig to OmegaConf DictConfig.

    Args:
        obj: Pydantic model, dict, or existing DictConfig.

    Returns:
        OmegaConf DictConfig.
    """
    if isinstance(obj, DictConfig):
        return obj
    if isinstance(obj, BaseModel):
        return OmegaConf.create(obj.model_dump(by_alias=True))
    if isinstance(obj, dict):
        return OmegaConf.create(obj)
    return obj
