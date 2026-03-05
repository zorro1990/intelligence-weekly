"""
LLM Provider 基类模块

定义LLM服务提供者的抽象基类，所有具体实现必须继承此类。
"""

from abc import ABC, abstractmethod
from typing import Any, AsyncIterator, Dict, List, Optional, Union
from dataclasses import dataclass
from enum import Enum


class ResponseFormat(str, Enum):
    """响应格式枚举"""
    TEXT = "text"
    JSON = "json"
    JSON_SCHEMA = "json_schema"


@dataclass
class TokenUsage:
    """Token使用量统计"""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        """合并两个TokenUsage"""
        return TokenUsage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
            total_tokens=self.total_tokens + other.total_tokens
        )


@dataclass
class LLMResponse:
    """LLM响应封装"""
    content: str
    model: str
    usage: TokenUsage
    finish_reason: Optional[str] = None
    raw_response: Optional[Dict[str, Any]] = None


class BaseLLMProvider(ABC):
    """
    LLM 服务提供者抽象基类

    所有具体LLM提供者（OpenAI、Claude、Ollama等）必须继承此类，
    实现统一的大语言模型调用接口。

    Examples:
        >>> class MyProvider(BaseLLMProvider):
        ...     async def generate(self, prompt, **kwargs):
        ...         # 实现生成逻辑
        ...         pass
    """

    def __init__(self, config: Dict[str, Any]):
        """
        初始化LLM提供者

        Args:
            config: 配置字典，包含model、api_key、base_url等
        """
        self.config = config
        self.model = config.get("model", "gpt-4o-mini")
        self.temperature = config.get("temperature", 0.3)
        self.max_tokens = config.get("max_tokens", 2000)
        self.timeout = config.get("timeout", 60)
        self.total_usage = TokenUsage()

    @abstractmethod
    async def generate(
        self,
        prompt: str,
        response_format: ResponseFormat = ResponseFormat.TEXT,
        json_schema: Optional[Dict[str, Any]] = None,
        **kwargs
    ) -> LLMResponse:
        """
        生成文本

        Args:
            prompt: 提示词
            response_format: 响应格式
            json_schema: JSON Schema（当response_format为JSON_SCHEMA时使用）
            **kwargs: 额外参数

        Returns:
            LLMResponse: 封装后的响应
        """
        pass

    @abstractmethod
    async def stream_generate(
        self,
        prompt: str,
        **kwargs
    ) -> AsyncIterator[str]:
        """
        流式生成

        Args:
            prompt: 提示词
            **kwargs: 额外参数

        Yields:
            str: 生成的文本片段
        """
        pass

    async def summarize(
        self,
        texts: List[str],
        max_length: int = 200,
        **kwargs
    ) -> LLMResponse:
        """
        生成摘要

        Args:
            texts: 待摘要的文本列表
            max_length: 摘要最大长度
            **kwargs: 额外参数

        Returns:
            LLMResponse: 包含摘要的响应
        """
        combined_text = "\n\n".join(texts)
        prompt = f"""请对以下内容生成摘要，限制在{max_length}字以内：

{combined_text}

摘要："""
        return await self.generate(prompt, **kwargs)

    async def analyze_sentiment(
        self,
        text: str,
        **kwargs
    ) -> LLMResponse:
        """
        情感分析

        Args:
            text: 待分析的文本
            **kwargs: 额外参数

        Returns:
            LLMResponse: 包含情感分析结果的响应
            结果格式：{"sentiment": "positive/negative/neutral", "score": 0.8, "confidence": 0.9}
        """
        prompt = f"""请分析以下内容的情感倾向，以JSON格式返回：

{text}

请返回以下格式的JSON：
{{
    "sentiment": "positive/negative/neutral/mixed",
    "score": 0.0,
    "confidence": 0.0
}}"""
        return await self.generate(
            prompt,
            response_format=ResponseFormat.JSON,
            **kwargs
        )

    async def extract_insights(
        self,
        context: str,
        prompt_template: Optional[str] = None,
        **kwargs
    ) -> LLMResponse:
        """
        提取关键洞察

        Args:
            context: 上下文内容
            prompt_template: 提示词模板
            **kwargs: 额外参数

        Returns:
            LLMResponse: 包含洞察列表的响应
        """
        if prompt_template is None:
            prompt_template = """请从以下内容中提取关键洞察，以JSON数组格式返回：

{context}

请返回以下格式的JSON数组：
[
    {{
        "type": "trend/opportunity/risk/competitor/product/market/other",
        "content": "洞察内容",
        "importance": "low/medium/high/critical"
    }}
]"""
        prompt = prompt_template.format(context=context)
        return await self.generate(
            prompt,
            response_format=ResponseFormat.JSON,
            **kwargs
        )

    def get_usage_stats(self) -> TokenUsage:
        """
        获取Token使用统计

        Returns:
            TokenUsage: Token使用量统计
        """
        return self.total_usage

    def reset_usage_stats(self) -> None:
        """重置Token使用统计"""
        self.total_usage = TokenUsage()

    def _update_usage(self, usage: TokenUsage) -> None:
        """更新使用量统计"""
        self.total_usage = self.total_usage + usage
