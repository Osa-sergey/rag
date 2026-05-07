"""Ollama LLM provider — ChatOllama wrapper.

Wraps ``langchain_ollama.ChatOllama``.
Constructor accepts ``OllamaLLMConfig`` (Pydantic model).
"""
from __future__ import annotations

from typing import Any

from pydantic import Field

from common.impl._base import _AdapterConfig
from common.interfaces.llm import BaseLLMProvider
from common.logging import get_logger

log = get_logger("common.impl.llm.ollama")


class OllamaLLMConfig(_AdapterConfig):
    """Config for Ollama LLM provider.

    Fields:
        model_name:  Ollama model tag (e.g. ``"deepseek-r1:7b"``).
        base_url:    Ollama API URL.
        temperature: Sampling temperature.
        max_tokens:  Maximum tokens in response (mapped to ``num_predict``).
    """

    _adapter_dotted = "common.impl.llm.ollama.OllamaLLMProvider"
    _base_class = BaseLLMProvider

    provider: str = "ollama"
    model_name: str = "deepseek-r1:7b"
    base_url: str = "http://localhost:11434"
    temperature: float = Field(0.3, ge=0.0, le=2.0)
    max_tokens: int = Field(1024, ge=1)


class OllamaLLMProvider(BaseLLMProvider):
    """LLM provider using a locally-running Ollama model.

    Args:
        cfg: ``OllamaLLMConfig`` instance.
    """

    ConfigClass = OllamaLLMConfig

    def __init__(self, cfg: OllamaLLMConfig) -> None:
        from langchain_ollama import ChatOllama

        self._model_name = cfg.model_name
        self._llm = ChatOllama(
            model=self._model_name,
            base_url=cfg.base_url,
            temperature=cfg.temperature,
            num_predict=cfg.max_tokens,
        )
        log.info("provider_initialized", model=self._model_name, base_url=cfg.base_url)

    @property
    def model_name(self) -> str:
        return self._model_name

    def invoke(self, messages: list | str, **kwargs: Any) -> Any:
        """Synchronously invoke the LLM."""
        if isinstance(messages, str):
            from langchain_core.messages import HumanMessage
            messages = [HumanMessage(content=messages)]
        return self._llm.invoke(messages, **kwargs)

    async def ainvoke(self, messages: list | str, **kwargs: Any) -> Any:
        """Asynchronously invoke the LLM."""
        if isinstance(messages, str):
            from langchain_core.messages import HumanMessage
            messages = [HumanMessage(content=messages)]
        return await self._llm.ainvoke(messages, **kwargs)
