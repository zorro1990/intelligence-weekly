"""
LLM 分析模块

提供大语言模型相关的功能，包括：
- BaseLLMProvider: LLM提供者抽象基类
- LiteLLMProvider: 基于litellm的LLM提供者实现
- PromptManager: Prompt模板管理
- LLMAnalyzer: LLM聚类分析器
- Summary: LLM分析摘要模型

Examples:
    >>> from src.llm import LiteLLMProvider, LLMAnalyzer, PromptManager
    >>>
    >>> # 创建LLM提供者
    >>> provider = LiteLLMProvider({
    ...     "model": "openai/gpt-4o",
    ...     "api_key": "your-api-key"
    ... })
    >>>
    >>> # 创建分析器
    >>> analyzer = LLMAnalyzer(provider)
    >>>
    >>> # 分析聚类
    >>> summary = await analyzer.analyze_cluster(cluster, items)
"""

from src.llm.base import (
    BaseLLMProvider,
    LLMResponse,
    ResponseFormat,
    TokenUsage,
)
from src.llm.provider import LiteLLMProvider
from src.llm.prompts import PromptManager, get_prompt_manager
from src.llm.analyzer import LLMAnalyzer

__all__ = [
    # 基类
    "BaseLLMProvider",
    "LLMResponse",
    "ResponseFormat",
    "TokenUsage",
    # 实现
    "LiteLLMProvider",
    # Prompt管理
    "PromptManager",
    "get_prompt_manager",
    # 分析器
    "LLMAnalyzer",
]
