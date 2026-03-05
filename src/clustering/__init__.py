"""
Clustering Module

情报周报系统聚类模块，提供内容主题聚类功能。

主要组件:
    - BaseClusterAlgorithm: 聚类算法抽象基类
    - KMeansClustering: 基于embedding的KMeans聚类
    - KeywordClustering: 基于关键词规则的轻量级聚类
    - HeatCalculator: 热度评分计算器
    - ClusterEngine: 聚类引擎主类

使用示例:
    >>> from src.clustering import ClusterEngine
    >>> engine = ClusterEngine(algorithm="kmeans", n_clusters=6)
    >>> clusters = engine.cluster(items)
    >>> clusters = engine.track_changes(clusters, previous_clusters)
"""

from src.clustering.base import (
    BaseClusterAlgorithm,
    ClusterResult,
    ClusteringError,
    InsufficientDataError,
    AlgorithmNotFittedError,
)
from src.clustering.heat import HeatCalculator, HeatFactors
from src.clustering.kmeans import KMeansClustering
from src.clustering.keyword import KeywordClustering
from src.clustering.engine import ClusterEngine

__version__ = "1.0.0"

__all__ = [
    # 基类
    "BaseClusterAlgorithm",
    "ClusterResult",
    "ClusteringError",
    "InsufficientDataError",
    "AlgorithmNotFittedError",
    # 算法实现
    "KMeansClustering",
    "KeywordClustering",
    # 热度计算
    "HeatCalculator",
    "HeatFactors",
    # 引擎
    "ClusterEngine",
]
