"""LangChain adapter for OpenAI chat completions."""

from functools import lru_cache

from langchain_openai import ChatOpenAI

from ..config import settings


@lru_cache(maxsize=1)
def get_chat_model() -> ChatOpenAI:
    return ChatOpenAI(
        model=settings.openai_model,
        base_url="https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
        api_key=settings.openai_api_key.get_secret_value(),
        timeout=settings.request_timeout,
        max_retries=3,
    )
