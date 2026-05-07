"""OpenAI-compatible LLM provider — ChatOpenAI wrapper.

Wraps ``langchain_openai.ChatOpenAI``. Works with DeepSeek, OpenRouter,
llama.cpp server, and any OpenAI-compatible API.
Constructor accepts ``OpenAICompatLLMConfig`` (Pydantic model).
"""
from __future__ import annotations

from typing import Any

from pydantic import Field

from common.impl._base import _AdapterConfig
from common.interfaces.llm import BaseLLMProvider
from common.logging import get_logger

log = get_logger("common.impl.llm.openai_compat")


class OpenAICompatLLMConfig(_AdapterConfig):
    """Config for OpenAI-compatible LLM provider.

    Fields:
        model_name:  Model identifier (e.g. ``"gpt-4o"``, ``"deepseek-chat"``).
        api_key:     API key for authentication.
        base_url:    API base URL.
        temperature: Sampling temperature.
        max_tokens:  Maximum tokens in response.
    """

    _adapter_dotted = "common.impl.llm.openai_compat.OpenAICompatLLMProvider"
    _base_class = BaseLLMProvider

    provider: str = "openai_compat"
    model_name: str = "gpt-4o"
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    temperature: float = Field(0.3, ge=0.0, le=2.0)
    max_tokens: int = Field(1024, ge=1)


class OpenAICompatLLMProvider(BaseLLMProvider):
    """LLM provider using an OpenAI-compatible Chat API.

    Args:
        cfg: ``OpenAICompatLLMConfig`` instance.
    """

    ConfigClass = OpenAICompatLLMConfig

    def __init__(self, cfg: OpenAICompatLLMConfig) -> None:
        from langchain_openai import ChatOpenAI

        self._model_name = cfg.model_name
        self._llm = ChatOpenAI(
            model=self._model_name,
            openai_api_key=cfg.api_key,
            openai_api_base=cfg.base_url,
            temperature=cfg.temperature,
            max_tokens=cfg.max_tokens,
            stream_usage=True,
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
