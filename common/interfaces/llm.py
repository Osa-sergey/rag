"""LLM provider interface — OpenAI-compatible, Ollama, etc."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseLLMProvider(ABC):
    """Abstract LLM provider.

    Implementations: OpenAICompatLLMProvider, OllamaLLMProvider, etc.
    """

    @abstractmethod
    def invoke(self, messages: list | str, **kwargs: Any) -> Any:
        """Synchronously invoke the LLM.

        Args:
            messages: Either a prompt string or a list of message dicts/objects.
            **kwargs: Additional provider-specific arguments.
        """

    @abstractmethod
    async def ainvoke(self, messages: list | str, **kwargs: Any) -> Any:
        """Asynchronously invoke the LLM.

        Args:
            messages: Either a prompt string or a list of message dicts/objects.
            **kwargs: Additional provider-specific arguments.
        """

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Model identifier string (e.g. ``"gpt-4o"``, ``"deepseek-r1:7b"``)."""
