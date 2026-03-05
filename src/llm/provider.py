"""
LiteLLM Provider 实现模块

基于 litellm 库的 LLM 提供者实现，支持多后端切换（OpenAI、Claude、Ollama等）。
"""

import json
import time
from typing import Any, AsyncIterator, Dict, Optional

import litellm
from litellm import acompletion, completion

from src.llm.base import BaseLLMProvider, LLMResponse, ResponseFormat, TokenUsage
from src.exceptions import LLMError


class LiteLLMProvider(BaseLLMProvider):
    """
    基于 litellm 的 LLM 提供者

    支持 OpenAI、Anthropic Claude、Ollama 等多种后端，
    通过统一的 litellm 接口进行调用。

    Examples:
        >>> config = {
        ...     "model": "openai/gpt-4o",
        ...     "api_key": "sk-xxx",
        ...     "temperature": 0.3,
        ...     "max_tokens": 2000
        ... }
        >>> provider = LiteLLMProvider(config)
        >>> response = await provider.generate("Hello, world!")
    """

    def __init__(self, config: Dict[str, Any]):
        """
        初始化 LiteLLM 提供者

        Args:
            config: 配置字典
                - model: 模型名称，如 "openai/gpt-4o", "anthropic/claude-3-opus"
                - api_key: API密钥
                - base_url: 自定义API基础URL（可选）
                - temperature: 温度参数（默认0.3）
                - max_tokens: 最大token数（默认2000）
                - timeout: 超时时间（默认60秒）
        """
        super().__init__(config)
        self.api_key = config.get("api_key")
        self.base_url = config.get("base_url")

        # 配置 litellm
        litellm.set_verbose = config.get("verbose", False)
        litellm.request_timeout = self.timeout

        # 设置API密钥环境
        if self.api_key:
            self._setup_api_key()

    def _setup_api_key(self) -> None:
        """设置API密钥到环境变量"""
        import os

        model_lower = self.model.lower()
        if "openai" in model_lower:
            os.environ["OPENAI_API_KEY"] = self.api_key
        elif "minimax" in model_lower:
            # MiniMax 可通过 openai 兼容接口接入
            os.environ["MINIMAX_API_KEY"] = self.api_key
            os.environ["OPENAI_API_KEY"] = self.api_key
        elif "anthropic" in model_lower or "claude" in model_lower:
            os.environ["ANTHROPIC_API_KEY"] = self.api_key
        elif "ollama" in model_lower:
            # Ollama 通常不需要API密钥
            pass

    def _build_messages(self, prompt: str) -> list:
        """
        构建消息列表

        Args:
            prompt: 提示词

        Returns:
            消息列表
        """
        return [
            {"role": "system", "content": "你是一个专业的游戏行业情报分析师，擅长从大量信息中提取关键洞察。"},
            {"role": "user", "content": prompt}
        ]

    def _build_completion_params(
        self,
        messages: list,
        response_format: ResponseFormat = ResponseFormat.TEXT,
        json_schema: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        构建 completion 参数

        Args:
            messages: 消息列表
            response_format: 响应格式
            json_schema: JSON Schema

        Returns:
            参数字典
        """
        params = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "timeout": self.timeout,
        }

        if self.base_url:
            params["api_base"] = self.base_url

        # 处理响应格式
        if response_format == ResponseFormat.JSON:
            params["response_format"] = {"type": "json_object"}
        elif response_format == ResponseFormat.JSON_SCHEMA and json_schema:
            # 检查模型是否支持 JSON Schema
            if "gpt-4" in self.model or "claude-3" in self.model:
                params["response_format"] = {
                    "type": "json_object",
                    "schema": json_schema
                }
            else:
                # 对于不支持的模型，在prompt中注入schema
                params["response_format"] = {"type": "json_object"}

        return params

    def _parse_usage(self, response: Any) -> TokenUsage:
        """
        解析Token使用量

        Args:
            response: litellm响应对象

        Returns:
            TokenUsage
        """
        try:
            usage = response.get("usage", {})
            return TokenUsage(
                prompt_tokens=usage.get("prompt_tokens", 0),
                completion_tokens=usage.get("completion_tokens", 0),
                total_tokens=usage.get("total_tokens", 0)
            )
        except Exception:
            return TokenUsage()

    def _extract_content(self, response: Any) -> str:
        """
        提取响应内容

        Args:
            response: litellm响应对象

        Returns:
            响应文本
        """
        try:
            choices = response.get("choices", [])
            if choices:
                return choices[0].get("message", {}).get("content", "")
            return ""
        except Exception as e:
            raise LLMError(f"Failed to extract content from response: {e}")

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
            json_schema: JSON Schema
            **kwargs: 额外参数

        Returns:
            LLMResponse

        Raises:
            LLMError: 调用失败时抛出
        """
        start_time = time.time()

        try:
            messages = self._build_messages(prompt)
            params = self._build_completion_params(messages, response_format, json_schema)
            params.update(kwargs)

            # 调用 litellm
            response = await acompletion(**params)

            # 解析响应
            content = self._extract_content(response)
            usage = self._parse_usage(response)
            finish_reason = response.get("choices", [{}])[0].get("finish_reason")

            # 更新统计
            self._update_usage(usage)

            processing_time = int((time.time() - start_time) * 1000)

            return LLMResponse(
                content=content,
                model=self.model,
                usage=usage,
                finish_reason=finish_reason,
                raw_response=response
            )

        except Exception as e:
            raise LLMError(f"LiteLLM generation failed: {e}")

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

        Raises:
            LLMError: 调用失败时抛出
        """
        try:
            messages = self._build_messages(prompt)
            params = self._build_completion_params(messages)
            params["stream"] = True
            params.update(kwargs)

            response = await acompletion(**params)

            async for chunk in response:
                delta = chunk.get("choices", [{}])[0].get("delta", {})
                content = delta.get("content", "")
                if content:
                    yield content

        except Exception as e:
            raise LLMError(f"LiteLLM stream generation failed: {e}")

    def generate_sync(
        self,
        prompt: str,
        response_format: ResponseFormat = ResponseFormat.TEXT,
        json_schema: Optional[Dict[str, Any]] = None,
        **kwargs
    ) -> LLMResponse:
        """
        同步生成文本

        Args:
            prompt: 提示词
            response_format: 响应格式
            json_schema: JSON Schema
            **kwargs: 额外参数

        Returns:
            LLMResponse

        Raises:
            LLMError: 调用失败时抛出
        """
        start_time = time.time()

        try:
            messages = self._build_messages(prompt)
            params = self._build_completion_params(messages, response_format, json_schema)
            params.update(kwargs)

            # 同步调用
            response = completion(**params)

            # 解析响应
            content = self._extract_content(response)
            usage = self._parse_usage(response)
            finish_reason = response.get("choices", [{}])[0].get("finish_reason")

            # 更新统计
            self._update_usage(usage)

            processing_time = int((time.time() - start_time) * 1000)

            return LLMResponse(
                content=content,
                model=self.model,
                usage=usage,
                finish_reason=finish_reason,
                raw_response=response
            )

        except Exception as e:
            raise LLMError(f"LiteLLM sync generation failed: {e}")

    @staticmethod
    def create_from_config(config: Dict[str, Any], model_name: Optional[str] = None) -> "LiteLLMProvider":
        """
        从配置创建提供者

        Args:
            config: 完整配置字典
            model_name: 指定模型名称，None则使用默认模型

        Returns:
            LiteLLMProvider实例
        """
        llm_config = config.get("llm", {})

        if model_name is None:
            model_name = llm_config.get("default_model", "gpt-4o-mini")

        models = llm_config.get("models", {})
        model_config = models.get(model_name, {})

        # 处理环境变量引用
        api_key = model_config.get("api_key", "")
        if api_key.startswith("${") and api_key.endswith("}"):
            import os
            env_var = api_key[2:-1]
            api_key = os.environ.get(env_var, "")

        return LiteLLMProvider({
            "model": model_config.get("model", model_name),
            "api_key": api_key,
            "base_url": model_config.get("api_base"),
            "temperature": model_config.get("temperature", 0.3),
            "max_tokens": model_config.get("max_tokens", 2000),
            "timeout": model_config.get("timeout", 60),
        })
