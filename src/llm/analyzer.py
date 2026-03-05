"""
LLM 分析器模块

负责使用LLM分析聚类内容，生成结构化摘要。
"""

import asyncio
import json
import time
from typing import Any, Dict, List, Optional, Set, Tuple
from uuid import uuid4

from src.llm.base import BaseLLMProvider, ResponseFormat
from src.llm.provider import LiteLLMProvider
from src.llm.prompts import PromptManager
from src.models.summary import Summary, Evidence, Insight
from src.exceptions import LLMError
import logging

logger = logging.getLogger(__name__)


class LLMAnalyzer:
    """
    LLM 分析器

    使用LLM对聚类内容进行智能分析，生成结构化摘要。
    支持单条分析和批量分析，包含evidence校验和错误重试。

    Examples:
        >>> provider = LiteLLMProvider({"model": "gpt-4o", "api_key": "xxx"})
        >>> analyzer = LLMAnalyzer(provider)
        >>> summary = await analyzer.analyze_cluster(cluster, items)
    """

    def __init__(
        self,
        provider: BaseLLMProvider,
        prompt_manager: Optional[PromptManager] = None,
        max_retries: int = 3,
        retry_delay: float = 2.0
    ):
        """
        初始化LLM分析器

        Args:
            provider: LLM提供者
            prompt_manager: Prompt管理器，None则创建默认
            max_retries: 最大重试次数
            retry_delay: 重试间隔（秒）
        """
        self.provider = provider
        self.prompt_manager = prompt_manager or PromptManager()
        self.max_retries = max_retries
        self.retry_delay = retry_delay

    def _build_json_schema(self) -> Dict[str, Any]:
        """
        构建JSON Schema用于强制结构化输出

        Returns:
            JSON Schema字典
        """
        return {
            "type": "object",
            "properties": {
                "short_summary": {
                    "type": "string",
                    "maxLength": 200,
                    "description": "一句话摘要（50字以内）"
                },
                "detailed_summary": {
                    "type": "string",
                    "maxLength": 2000,
                    "description": "详细摘要（500字以内）"
                },
                "key_points": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 10,
                    "description": "关键要点列表"
                },
                "what_changed": {
                    "type": "string",
                    "maxLength": 1000,
                    "description": "发生了什么变化"
                },
                "why_it_matters": {
                    "type": "string",
                    "maxLength": 1000,
                    "description": "为什么重要"
                },
                "actions": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 5,
                    "description": "建议行动"
                },
                "evidence": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "item_id": {"type": "string"},
                            "quote": {"type": "string"},
                            "relevance": {"type": "number", "minimum": 0, "maximum": 1}
                        },
                        "required": ["item_id", "quote", "relevance"]
                    },
                    "description": "支撑证据列表"
                },
                "overall_sentiment": {
                    "type": "string",
                    "enum": ["positive", "negative", "neutral", "mixed"],
                    "description": "整体情感倾向"
                },
                "sentiment_score": {
                    "type": "number",
                    "minimum": -1,
                    "maximum": 1,
                    "description": "情感分数"
                },
                "sentiment_confidence": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 1,
                    "description": "置信度"
                },
                "insights": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {
                                "type": "string",
                                "enum": ["trend", "opportunity", "risk", "competitor", "product", "market", "other"]
                            },
                            "content": {"type": "string", "maxLength": 500},
                            "importance": {
                                "type": "string",
                                "enum": ["low", "medium", "high", "critical"]
                            }
                        },
                        "required": ["type", "content", "importance"]
                    },
                    "description": "洞察列表"
                },
                "mentioned_competitors": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "提及的竞品名称"
                },
                "mentioned_products": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "提及的产品/游戏名称"
                },
                "topic_category": {
                    "type": "string",
                    "description": "主题分类"
                },
                "urgency_level": {
                    "type": "string",
                    "enum": ["low", "normal", "high", "urgent"],
                    "description": "紧急程度"
                }
            },
            "required": [
                "short_summary",
                "detailed_summary",
                "overall_sentiment",
                "sentiment_score",
                "sentiment_confidence"
            ]
        }

    def _format_items_for_prompt(self, items: List[Dict[str, Any]]) -> str:
        """
        格式化items用于Prompt

        Args:
            items: 数据项列表

        Returns:
            格式化后的文本
        """
        formatted = []
        for i, item in enumerate(items[:15], 1):  # 最多取15条
            title = item.get('title', '无标题')
            content = item.get('content_text', item.get('content', ''))[:400]
            source = item.get('source_name', '未知来源')
            uuid = item.get('uuid', '')
            formatted.append(
                f"[{i}] 标题: {title}\n"
                f"    来源: {source}\n"
                f"    UUID: {uuid}\n"
                f"    内容: {content}..."
            )
        return "\n\n".join(formatted)

    async def analyze_cluster(
        self,
        cluster: Any,
        items: List[Dict[str, Any]],
        validate_evidence: bool = True
    ) -> Summary:
        """
        分析单个聚类

        Args:
            cluster: 聚类对象（需有id, topic_keywords, representative_title等属性）
            items: 聚类成员详情列表
            validate_evidence: 是否校验evidence

        Returns:
            Summary: 分析摘要

        Raises:
            LLMError: 分析失败时抛出
        """
        start_time = time.time()
        cluster_id = getattr(cluster, 'id', str(uuid4()))

        # 构建Prompt
        items_text = self._format_items_for_prompt(items)
        keywords = getattr(cluster, 'topic_keywords', [])
        source_dist = getattr(cluster, 'source_distribution', {})
        sentiment_dist = getattr(cluster, 'sentiment_distribution', {})

        prompt = self.prompt_manager.build_cluster_analysis_prompt(
            cluster_topic=getattr(cluster, 'representative_title', '未知主题'),
            items=items,
            keywords=keywords,
            source_distribution=source_dist,
            sentiment_distribution=sentiment_dist
        )

        # 添加输出格式说明
        prompt += f"""

请基于以上内容生成分析报告，以JSON格式返回，严格遵循以下schema：

{json.dumps(self._build_json_schema(), indent=2, ensure_ascii=False)}

注意：
1. evidence中的item_id必须是以下有效的UUID之一：{[item.get('uuid') for item in items]}
2. 确保JSON格式正确，可以被解析
3. 所有字符串使用UTF-8编码
"""

        # 重试逻辑
        last_error = None
        for attempt in range(self.max_retries):
            try:
                response = await self.provider.generate(
                    prompt=prompt,
                    response_format=ResponseFormat.JSON,
                    json_schema=self._build_json_schema()
                )

                # 解析JSON响应
                try:
                    result = json.loads(response.content)
                except json.JSONDecodeError as e:
                    # 尝试提取JSON部分
                    content = response.content
                    json_start = content.find('{')
                    json_end = content.rfind('}')
                    if json_start >= 0 and json_end > json_start:
                        result = json.loads(content[json_start:json_end+1])
                    else:
                        raise LLMError(f"Failed to parse JSON response: {e}")

                # 构建Summary对象
                processing_time = int((time.time() - start_time) * 1000)

                # 处理evidence
                evidence_list = []
                valid_item_ids = {item.get('uuid') for item in items}
                for ev in result.get('evidence', []):
                    if not validate_evidence or ev.get('item_id') in valid_item_ids:
                        evidence_list.append(Evidence(
                            item_id=ev['item_id'],
                            quote=ev.get('quote', ''),
                            relevance=ev.get('relevance', 0.5)
                        ))

                # 处理insights
                insights_list = []
                for ins in result.get('insights', []):
                    insights_list.append(Insight(
                        type=ins.get('type', 'other'),
                        content=ins.get('content', ''),
                        importance=ins.get('importance', 'medium')
                    ))

                summary = Summary(
                    cluster_id=cluster_id,
                    short_summary=result.get('short_summary', ''),
                    detailed_summary=result.get('detailed_summary', ''),
                    key_points=result.get('key_points', []),
                    what_changed=result.get('what_changed', ''),
                    why_it_matters=result.get('why_it_matters', ''),
                    actions=result.get('actions', []),
                    evidence=evidence_list,
                    overall_sentiment=result.get('overall_sentiment', 'neutral'),
                    sentiment_score=result.get('sentiment_score', 0.0),
                    sentiment_confidence=result.get('sentiment_confidence', 0.0),
                    insights=insights_list,
                    mentioned_competitors=result.get('mentioned_competitors', []),
                    mentioned_products=result.get('mentioned_products', []),
                    topic_category=result.get('topic_category'),
                    urgency_level=result.get('urgency_level', 'normal'),
                    llm_model=response.model,
                    tokens_used=response.usage.total_tokens,
                    prompt_tokens=response.usage.prompt_tokens,
                    completion_tokens=response.usage.completion_tokens,
                    processing_time_ms=processing_time,
                    raw_response=response.content if logger.isEnabledFor(logging.DEBUG) else None
                )

                # 校验evidence
                if validate_evidence:
                    invalid_ids = summary.validate_evidence(valid_item_ids)
                    if invalid_ids:
                        logger.warning(f"Cluster {cluster_id}: Invalid evidence item_ids: {invalid_ids}")

                return summary

            except Exception as e:
                last_error = e
                logger.warning(f"Attempt {attempt + 1}/{self.max_retries} failed for cluster {cluster_id}: {e}")
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(self.retry_delay * (attempt + 1))  # 指数退避

        # 所有重试都失败
        raise LLMError(f"Failed to analyze cluster {cluster_id} after {self.max_retries} attempts: {last_error}")

    async def batch_analyze(
        self,
        clusters: List[Any],
        items_map: Dict[str, Dict[str, Any]],
        max_concurrency: int = 5,
        validate_evidence: bool = True
    ) -> List[Summary]:
        """
        批量分析多个聚类

        Args:
            clusters: 聚类对象列表
            items_map: item_uuid到item的映射字典
            max_concurrency: 最大并发数
            validate_evidence: 是否校验evidence

        Returns:
            Summary列表
        """
        semaphore = asyncio.Semaphore(max_concurrency)

        async def analyze_with_limit(cluster: Any) -> Tuple[str, Optional[Summary]]:
            async with semaphore:
                cluster_id = getattr(cluster, 'id', str(uuid4()))
                item_uuids = getattr(cluster, 'item_uuids', [])
                items = [items_map.get(uuid) for uuid in item_uuids if uuid in items_map]

                if not items:
                    logger.warning(f"Cluster {cluster_id}: No valid items found")
                    return cluster_id, None

                try:
                    summary = await self.analyze_cluster(cluster, items, validate_evidence)
                    return cluster_id, summary
                except Exception as e:
                    logger.error(f"Failed to analyze cluster {cluster_id}: {e}")
                    return cluster_id, None

        # 并发执行
        tasks = [analyze_with_limit(cluster) for cluster in clusters]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # 收集成功的结果
        summaries = []
        for result in results:
            if isinstance(result, Exception):
                logger.error(f"Batch analysis task failed: {result}")
                continue
            cluster_id, summary = result
            if summary:
                summaries.append(summary)

        return summaries

    async def analyze_with_fallback(
        self,
        cluster: Any,
        items: List[Dict[str, Any]],
        fallback_providers: List[BaseLLMProvider],
        validate_evidence: bool = True
    ) -> Summary:
        """
        带降级策略的聚类分析

        Args:
            cluster: 聚类对象
            items: 聚类成员详情
            fallback_providers: 降级LLM提供者列表
            validate_evidence: 是否校验evidence

        Returns:
            Summary

        Raises:
            LLMError: 所有提供者都失败时抛出
        """
        providers = [self.provider] + fallback_providers
        last_error = None

        for provider in providers:
            try:
                # 临时切换提供者
                original_provider = self.provider
                self.provider = provider

                summary = await self.analyze_cluster(cluster, items, validate_evidence)

                # 恢复原始提供者
                self.provider = original_provider

                return summary

            except Exception as e:
                last_error = e
                provider_name = getattr(provider, 'model', 'unknown')
                logger.warning(f"Provider {provider_name} failed: {e}, trying fallback...")
                continue

        raise LLMError(f"All providers failed. Last error: {last_error}")

    def get_usage_stats(self) -> Dict[str, Any]:
        """
        获取Token使用统计

        Returns:
            统计信息字典
        """
        usage = self.provider.get_usage_stats()
        return {
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "total_tokens": usage.total_tokens
        }

    def reset_usage_stats(self) -> None:
        """重置Token使用统计"""
        self.provider.reset_usage_stats()
