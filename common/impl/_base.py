"""Base class for adapter config models.

Provides shared ``class_`` field, ``model_config``, and
``model_validator(mode="after")`` that calls ``resolve_class()`` for
``issubclass`` verification during ``model_validate()``.

Subclasses must set::

    _adapter_dotted: ClassVar[str]  # dotted path to adapter class
    _base_class: ClassVar[type]     # ABC to check issubclass against
"""
from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, Field, model_validator

from common.config.resolver import resolve_class


class _AdapterConfig(BaseModel):
    """Base config with built-in issubclass validation.

    Subclasses declare ``_adapter_dotted`` and ``_base_class`` as
    ``ClassVar`` — Pydantic excludes ``ClassVar`` from the schema,
    so they never appear in JSON/YAML config.
    """

    class_: str | None = Field(
        None, alias="_class_",
        description="Dotted path for dynamic class resolution",
    )

    _adapter_dotted: ClassVar[str] = ""
    _base_class: ClassVar[type] = None  # type: ignore[assignment]

    model_config = {"extra": "allow", "populate_by_name": True}

    @model_validator(mode="after")
    def _validate_adapter(self):
        path = self.class_ or self._adapter_dotted
        if path and self._base_class:
            resolve_class(path, self._base_class)
        return self
