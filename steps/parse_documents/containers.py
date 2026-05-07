"""DI container for parse_documents step."""
from __future__ import annotations

from dependency_injector import containers, providers

from common.config.resolver import resolve_class
from steps.parse_documents.schemas import ParseDocumentsConfig
from steps.parse_documents.interfaces import BaseStructurizer, BaseTextRenderer


def _create_structurizer(cfg: ParseDocumentsConfig) -> BaseStructurizer:
    adapter_cfg = cfg.structurizer
    class_path = adapter_cfg.class_ or adapter_cfg._adapter_dotted
    adapter_cls = resolve_class(class_path, BaseStructurizer)
    if hasattr(adapter_cls, "ConfigClass"):
        impl_cfg = adapter_cls.ConfigClass.model_validate(adapter_cfg.model_dump(by_alias=True))
        return adapter_cls(impl_cfg)
    return adapter_cls()


def _create_text_renderer(cfg: ParseDocumentsConfig) -> BaseTextRenderer:
    adapter_cfg = cfg.text_renderer
    class_path = adapter_cfg.class_ or adapter_cfg._adapter_dotted
    adapter_cls = resolve_class(class_path, BaseTextRenderer)
    if hasattr(adapter_cls, "ConfigClass"):
        impl_cfg = adapter_cls.ConfigClass.model_validate(adapter_cfg.model_dump(by_alias=True))
        return adapter_cls(impl_cfg)
    return adapter_cls()


class ParseDocumentsContainer(containers.DeclarativeContainer):
    """Wires the parse_documents step's local interfaces."""

    config = providers.Dependency(instance_of=ParseDocumentsConfig)

    structurizer = providers.Singleton(
        _create_structurizer,
        cfg=config,
    )

    text_renderer = providers.Singleton(
        _create_text_renderer,
        cfg=config,
    )
