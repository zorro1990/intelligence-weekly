"""
数据处理流程模块

实现完整的数据处理流水线，包括：
1. 数据清洗 (DataCleaner)
2. 质量评分 (QualityScorer)
3. 去重处理 (Deduplicator)
4. 游戏行业分类 (GameIndustryClassifier)
5. 特征提取

将RawItem转换为CleanItem的完整流程。
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field

from src.models.raw_item import RawItem
from src.models.clean_item import CleanItem
from src.processors.cleaner import DataCleaner
from src.processors.quality_scorer import QualityScorer
from src.processors.deduplicator import Deduplicator, IncrementalDeduplicator
from src.processors.game_classifier import GameIndustryClassifier
from src.utils.hash import SimHash
from src.exceptions import DataValidationError

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    """
    流水线处理结果

    Attributes:
        success: 是否成功
        clean_item: 清洗后的数据项（成功时）
        error_message: 错误信息（失败时）
        processing_time_ms: 处理耗时（毫秒）
        stage_results: 各阶段处理结果
    """
    success: bool = False
    clean_item: Optional[CleanItem] = None
    error_message: Optional[str] = None
    processing_time_ms: float = 0.0
    stage_results: Dict[str, Any] = field(default_factory=dict)


@dataclass
class BatchPipelineResult:
    """
    批量流水线处理结果

    Attributes:
        total_count: 总输入数量
        success_count: 成功处理数量
        failed_count: 处理失败数量
        duplicate_count: 重复项数量
        low_quality_count: 低质量数量
        unique_items: 唯一数据项列表
        duplicate_items: 重复数据项列表
        failed_items: 处理失败的数据项列表
        processing_time_ms: 总处理耗时（毫秒）
        stats: 统计信息
    """
    total_count: int = 0
    success_count: int = 0
    failed_count: int = 0
    duplicate_count: int = 0
    low_quality_count: int = 0
    unique_items: List[CleanItem] = field(default_factory=list)
    duplicate_items: List[CleanItem] = field(default_factory=list)
    failed_items: List[Tuple[RawItem, str]] = field(default_factory=list)
    processing_time_ms: float = 0.0
    stats: Dict[str, Any] = field(default_factory=dict)


class DataProcessorPipeline:
    """
    数据处理流水线

    实现从RawItem到CleanItem的完整转换流程：
    1. 数据清洗 - 清理HTML、标准化文本
    2. 质量评分 - 评估内容质量
    3. 质量过滤 - 过滤低质量内容
    4. 去重处理 - 三层去重策略
    5. 游戏分类 - 五维度分类标注
    6. 特征提取 - SimHash、关键词等

    Attributes:
        cleaner: 数据清洗器
        quality_scorer: 质量评分器
        deduplicator: 去重引擎
        classifier: 游戏行业分类器
        config: 流水线配置

    Examples:
        >>> pipeline = DataProcessorPipeline()
        >>> result = pipeline.process(raw_item)
        >>> if result.success:
        ...     print(f"Processed: {result.clean_item.title}")

        >>> # 批量处理
        >>> batch_result = pipeline.process_batch(raw_items)
        >>> print(f"Success: {batch_result.success_count}/{batch_result.total_count}")
    """

    def __init__(
        self,
        min_quality_score: float = 0.3,
        min_content_length: int = 100,
        title_similarity_threshold: float = 90.0,
        simhash_max_distance: int = 3,
        classification_confidence: float = 0.3,
        enable_deduplication: bool = True,
        enable_classification: bool = True,
    ):
        """
        初始化数据处理流水线

        Args:
            min_quality_score: 最低质量评分阈值
            min_content_length: 最小内容长度
            title_similarity_threshold: 标题相似度阈值
            simhash_max_distance: SimHash最大汉明距离
            classification_confidence: 分类最小置信度
            enable_deduplication: 是否启用去重
            enable_classification: 是否启用分类
        """
        self.config = {
            "min_quality_score": min_quality_score,
            "min_content_length": min_content_length,
            "title_similarity_threshold": title_similarity_threshold,
            "simhash_max_distance": simhash_max_distance,
            "classification_confidence": classification_confidence,
            "enable_deduplication": enable_deduplication,
            "enable_classification": enable_classification,
        }

        # 初始化各处理器
        self.cleaner = DataCleaner(min_content_length=min_content_length)
        self.quality_scorer = QualityScorer(min_quality_score=min_quality_score)
        self.deduplicator = Deduplicator(
            title_similarity_threshold=title_similarity_threshold,
            simhash_max_distance=simhash_max_distance
        )
        self.classifier = GameIndustryClassifier(
            min_confidence=classification_confidence
        )

        logger.info(
            f"DataProcessorPipeline initialized with "
            f"min_quality_score={min_quality_score}, "
            f"deduplication={enable_deduplication}, "
            f"classification={enable_classification}"
        )

    def process(self, raw_item: RawItem) -> PipelineResult:
        """
        处理单个原始数据项

        Args:
            raw_item: 原始数据项

        Returns:
            处理结果
        """
        import time
        start_time = time.time()

        result = PipelineResult()
        stage_results = {}

        try:
            # Stage 1: 数据清洗
            logger.debug(f"Stage 1: Cleaning item {raw_item.uuid}")
            clean_result = self.cleaner.clean(raw_item)

            if clean_result is None:
                result.error_message = "Data cleaning failed or content too short"
                result.processing_time_ms = (time.time() - start_time) * 1000
                return result

            content_text, word_count = clean_result
            stage_results["cleaning"] = {"success": True, "word_count": word_count}

            # Stage 2: 质量评分
            logger.debug(f"Stage 2: Scoring quality for item {raw_item.uuid}")
            quality_score = self.quality_scorer.calculate(raw_item, word_count)
            stage_results["quality_scoring"] = {"score": quality_score}

            # Stage 3: 质量过滤
            if not self.quality_scorer.is_quality_acceptable(quality_score):
                result.error_message = f"Quality score too low: {quality_score}"
                result.processing_time_ms = (time.time() - start_time) * 1000
                stage_results["quality_filter"] = {"passed": False, "score": quality_score}
                result.stage_results = stage_results
                return result

            stage_results["quality_filter"] = {"passed": True, "score": quality_score}

            # Stage 4: 计算SimHash
            logger.debug(f"Stage 4: Computing SimHash for item {raw_item.uuid}")
            simhash = SimHash(content_text).hash_str
            stage_results["simhash"] = {"hash": simhash}

            # Stage 5: 创建CleanItem
            clean_item = CleanItem.from_raw_item(
                raw_item=raw_item,
                content_text=content_text,
                quality_score=quality_score,
                word_count=word_count,
                simhash=simhash,
                processed_at=datetime.utcnow(),
            )

            # Stage 6: 去重检查
            if self.config["enable_deduplication"]:
                logger.debug(f"Stage 6: Checking duplicates for item {raw_item.uuid}")
                dedup_result = self.deduplicator.check(clean_item)
                stage_results["deduplication"] = {
                    "is_duplicate": dedup_result.is_duplicate,
                    "method": dedup_result.method,
                    "confidence": dedup_result.confidence,
                }

                if dedup_result.is_duplicate:
                    clean_item.is_duplicate = True
                    clean_item.duplicate_of = dedup_result.duplicate_of
                    # 仍然返回成功，但标记为重复
            else:
                stage_results["deduplication"] = {"enabled": False}

            # Stage 7: 游戏行业分类
            if self.config["enable_classification"]:
                logger.debug(f"Stage 7: Classifying item {raw_item.uuid}")
                classification = self.classifier.classify(clean_item)
                clean_item.game_dimensions = classification.to_dict()
                clean_item.category = classification.get_primary_dimension()
                stage_results["classification"] = {
                    "primary_dimension": clean_item.category,
                    "dimensions": {
                        "competitor": classification.competitor,
                        "tech": classification.tech,
                        "policy": classification.policy,
                        "market": classification.market,
                        "sentiment": classification.sentiment,
                    }
                }
            else:
                stage_results["classification"] = {"enabled": False}

            # 如果通过去重检查，添加到去重索引
            if self.config["enable_deduplication"] and not clean_item.is_duplicate:
                self.deduplicator.add_to_index(clean_item)

            result.success = True
            result.clean_item = clean_item
            result.stage_results = stage_results

        except DataValidationError as e:
            result.error_message = f"Validation error: {str(e)}"
            logger.warning(f"Validation error processing item {raw_item.uuid}: {e}")
        except Exception as e:
            result.error_message = f"Processing error: {str(e)}"
            logger.error(f"Error processing item {raw_item.uuid}: {e}", exc_info=True)

        result.processing_time_ms = (time.time() - start_time) * 1000
        return result

    def process_batch(
        self,
        raw_items: List[RawItem],
        skip_deduplication: bool = False
    ) -> BatchPipelineResult:
        """
        批量处理原始数据项

        Args:
            raw_items: 原始数据项列表
            skip_deduplication: 是否跳过此批次的去重（用于增量处理）

        Returns:
            批量处理结果
        """
        import time
        start_time = time.time()

        result = BatchPipelineResult()
        result.total_count = len(raw_items)

        # 第一阶段：清洗和质量评分
        quality_passed_items: List[CleanItem] = []

        for raw_item in raw_items:
            pipeline_result = self.process_single_without_dedup(raw_item)

            if not pipeline_result.success:
                error_message = pipeline_result.error_message or "Unknown error"
                if "Quality score too low" in error_message:
                    result.low_quality_count += 1
                    # 低质量项也需要输出到 failed_items，避免调用方无法落库失败状态导致反复重试。
                    result.failed_items.append((raw_item, error_message))
                else:
                    result.failed_count += 1
                    result.failed_items.append((raw_item, error_message))
                continue

            quality_passed_items.append(pipeline_result.clean_item)

        # 第二阶段：批量去重
        if self.config["enable_deduplication"] and not skip_deduplication:
            unique_items, duplicate_items = self.deduplicator.deduplicate_batch(quality_passed_items)
            result.unique_items = unique_items
            result.duplicate_items = duplicate_items
            result.duplicate_count = len(duplicate_items)
            result.success_count = len(unique_items)
        else:
            result.unique_items = quality_passed_items
            result.success_count = len(quality_passed_items)

        # 计算统计信息
        result.processing_time_ms = (time.time() - start_time) * 1000
        result.stats = self._calculate_stats(result)

        logger.info(
            f"Batch processing complete: "
            f"total={result.total_count}, "
            f"success={result.success_count}, "
            f"duplicates={result.duplicate_count}, "
            f"low_quality={result.low_quality_count}, "
            f"failed={result.failed_count}, "
            f"time={result.processing_time_ms:.1f}ms"
        )

        return result

    def process_single_without_dedup(self, raw_item: RawItem) -> PipelineResult:
        """
        处理单个项目（不去重，用于批量处理的预检查）

        Args:
            raw_item: 原始数据项

        Returns:
            处理结果
        """
        import time
        start_time = time.time()

        result = PipelineResult()

        try:
            # 数据清洗
            clean_result = self.cleaner.clean(raw_item)
            if clean_result is None:
                result.error_message = "Data cleaning failed"
                result.processing_time_ms = (time.time() - start_time) * 1000
                return result

            content_text, word_count = clean_result

            # 质量评分
            quality_score = self.quality_scorer.calculate(raw_item, word_count)
            if not self.quality_scorer.is_quality_acceptable(quality_score):
                result.error_message = f"Quality score too low: {quality_score}"
                result.processing_time_ms = (time.time() - start_time) * 1000
                return result

            # 计算SimHash
            simhash = SimHash(content_text).hash_str

            # 创建CleanItem
            clean_item = CleanItem.from_raw_item(
                raw_item=raw_item,
                content_text=content_text,
                quality_score=quality_score,
                word_count=word_count,
                simhash=simhash,
                processed_at=datetime.utcnow(),
            )

            # 游戏行业分类
            if self.config["enable_classification"]:
                classification = self.classifier.classify(clean_item)
                clean_item.game_dimensions = classification.to_dict()
                clean_item.category = classification.get_primary_dimension()

            result.success = True
            result.clean_item = clean_item

        except Exception as e:
            result.error_message = str(e)
            logger.error(f"Error in process_single_without_dedup: {e}")

        result.processing_time_ms = (time.time() - start_time) * 1000
        return result

    def _calculate_stats(self, result: BatchPipelineResult) -> Dict[str, Any]:
        """
        计算处理统计信息

        Args:
            result: 批量处理结果

        Returns:
            统计信息字典
        """
        stats = {
            "total_items": result.total_count,
            "success_rate": result.success_count / result.total_count if result.total_count > 0 else 0,
            "duplicate_rate": result.duplicate_count / result.total_count if result.total_count > 0 else 0,
            "low_quality_rate": result.low_quality_count / result.total_count if result.total_count > 0 else 0,
            "failure_rate": result.failed_count / result.total_count if result.total_count > 0 else 0,
            "avg_processing_time_ms": result.processing_time_ms / result.total_count if result.total_count > 0 else 0,
        }

        # 分类统计
        if result.unique_items and self.config["enable_classification"]:
            dimension_counts = {
                "competitor": 0,
                "tech": 0,
                "policy": 0,
                "market": 0,
                "sentiment": 0,
            }

            for item in result.unique_items:
                if item.game_dimensions:
                    for dim in dimension_counts.keys():
                        if item.game_dimensions.get(dim):
                            dimension_counts[dim] += 1

            stats["dimension_distribution"] = dimension_counts

        # 质量分数分布
        if result.unique_items:
            quality_scores = [item.quality_score for item in result.unique_items]
            stats["quality_stats"] = {
                "min": min(quality_scores),
                "max": max(quality_scores),
                "avg": sum(quality_scores) / len(quality_scores),
            }

        return stats

    def get_deduplicator_stats(self) -> Dict[str, int]:
        """
        获取去重器统计信息

        Returns:
            去重器统计
        """
        return self.deduplicator.get_index_stats()

    def clear_deduplicator_index(self) -> None:
        """清空去重索引"""
        self.deduplicator.clear_index()
        logger.info("Deduplicator index cleared")


class IncrementalDataProcessorPipeline(DataProcessorPipeline):
    """
    增量数据处理流水线

    支持从已有数据加载索引，用于增量处理新数据。
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 替换为增量去重器
        self.deduplicator = IncrementalDeduplicator(
            title_similarity_threshold=self.config["title_similarity_threshold"],
            simhash_max_distance=self.config["simhash_max_distance"]
        )

    def load_existing_items(self, existing_items: List[CleanItem]) -> int:
        """
        加载已有数据项到索引

        Args:
            existing_items: 已有数据项列表

        Returns:
            加载的项目数量
        """
        return self.deduplicator.load_from_items(existing_items)

    def process_incremental(
        self,
        new_items: List[RawItem]
    ) -> BatchPipelineResult:
        """
        增量处理新数据项

        Args:
            new_items: 新数据项列表

        Returns:
            批量处理结果
        """
        return self.process_batch(new_items, skip_deduplication=False)
