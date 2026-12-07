"""大模型调用：用 LangChain 的 ChatModel 统一 DeepSeek 和千问，chat() 薄包装统一记录 token 用量与耗时。

命令行自测：uv run python -m metric_sleuth.llm "GMV 是什么？用一句话回答"
"""

import sys
import time
from functools import lru_cache
from typing import NamedTuple

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_deepseek import ChatDeepSeek
from langchain_openai import ChatOpenAI

from metric_sleuth.config import get_llm_settings


class ChatResult(NamedTuple):
    content: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    finish_reason: str


@lru_cache
def get_chat_model(temperature: float = 0.0, max_tokens: int | None = None) -> BaseChatModel:
    settings = get_llm_settings()
    target = settings.current()
    if settings.llm_provider == "deepseek":
        return ChatDeepSeek(
            model=target.model,
            api_key=target.api_key.get_secret_value(),
            api_base=target.base_url,                        # ChatDeepSeek 把地址叫 api_base
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=60,
            max_retries=2,
        )
    return ChatOpenAI(                                       # 千问：走 OpenAI 兼容接口
        model=target.model,
        api_key=target.api_key.get_secret_value(),
        base_url=target.base_url,                            # ChatOpenAI 把地址叫 base_url
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=60,
        max_retries=2,
    )


def chat(messages: list[BaseMessage], temperature: float = 0.0, max_tokens: int | None = None) -> ChatResult:
    model = get_chat_model(temperature, max_tokens)
    t0 = time.perf_counter()
    ai = model.invoke(messages)
    latency_ms = (time.perf_counter() - t0) * 1000
    usage = ai.usage_metadata or {}       # LangChain 统一的 token 用量：input_tokens / output_tokens
    meta = ai.response_metadata           # 厂商原始信息：model_name、finish_reason 等
    return ChatResult(
        content=str(ai.content),
        model=meta.get("model_name", ""),
        input_tokens=usage.get("input_tokens", 0),
        output_tokens=usage.get("output_tokens", 0),
        latency_ms=latency_ms,
        finish_reason=meta.get("finish_reason", ""),
    )


def main() -> None:
    question = " ".join(sys.argv[1:]) or "GMV 是什么？用一句话回答"
    r = chat([HumanMessage(question)])
    print(r.content)
    print(
        f"模型：{r.model}  输入 {r.input_tokens} token，输出 {r.output_tokens} token，"
        f"耗时 {r.latency_ms:.0f} ms，结束原因：{r.finish_reason}"
    )


if __name__ == "__main__":
    main()
