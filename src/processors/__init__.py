"""
数据处理模块

提供数据清洗、去重、质量评分和游戏行业分类等功能。

主要组件：
- DataCleaner: 数据清洗器，清理HTML标签、标准化文本
- QualityScorer: 质量评分器，评估内容质量
- Deduplicator: 去重引擎，三层去重策略
- GameIndustryClassifier: 游戏行业分类器，五维度分类
- DataProcessorPipeline: 数据处理流水线，整合所有处理步骤

使用示例：
    >>> from src.processors import DataProcessorPipeline
    >>> pipeline = DataProcessorPipeline()
    >>> result = pipeline.process(raw_item)
    >>> if result.success:
    ...     print(result.clean_item.title)

批量处理：
    >>> batch_result = pipeline.process_batch(raw_items)
    >>> print(f"Processed: {batch_result.success_count}/{batch_result.total_count}")
"""

from src.processors.cleaner import DataCleaner
from src.processors.quality_scorer import QualityScorer
from src.processors.deduplicator import (
    Deduplicator,
    IncrementalDeduplicator,
    DedupResult,
)
from src.processors.game_classifier import (
    GameIndustryClassifier,
    GameDimensionResult,
)
from src.processors.pipeline import (
    DataProcessorPipeline,
    IncrementalDataProcessorPipeline,
    PipelineResult,
    BatchPipelineResult,
)

__all__ = [
    # 清洗器
    "DataCleaner",

    # 质量评分器
    "QualityScorer",

    # 去重器
    "Deduplicator",
    "IncrementalDeduplicator",
    "DedupResult",

    # 分类器
    "GameIndustryClassifier",
    "GameDimensionResult",

    # 流水线
    "DataProcessorPipeline",
    "IncrementalDataProcessorPipeline",
    "PipelineResult",
    "BatchPipelineResult",
]

__version__ = "1.0.0"
