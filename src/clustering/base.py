"""
Base Cluster Algorithm

聚类算法抽象基类，定义所有聚类算法必须实现的接口。
遵循 interfaces.md 中的契约定义。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional, Dict, Any
from datetime import datetime

import numpy as np


@dataclass
class ClusterResult:
    """
    聚类结果数据类

    Attributes:
        labels: 每个样本的簇标签，-1表示噪声
        n_clusters: 聚类数量（不含噪声）
        cluster_centers: 簇中心向量（可选）
        cluster_sizes: 每个簇的样本数量
        noise_count: 噪声点数量
        metadata: 额外元数据
    """
    labels: np.ndarray
    n_clusters: int
    cluster_centers: Optional[np.ndarray] = None
    cluster_sizes: Optional[Dict[int, int]] = None
    noise_count: int = 0
    metadata: Dict[str, Any] = None

    def __post_init__(self):
        """初始化后计算簇大小"""
        if self.cluster_sizes is None and self.labels is not None:
            unique, counts = np.unique(self.labels, return_counts=True)
            self.cluster_sizes = dict(zip(unique.tolist(), counts.tolist()))
            # 计算噪声点数量
            if -1 in self.cluster_sizes:
                self.noise_count = self.cluster_sizes[-1]

    def get_cluster_items(self, cluster_id: int) -> List[int]:
        """
        获取指定簇的所有样本索引

        Args:
            cluster_id: 簇标签

        Returns:
            样本索引列表
        """
        return np.where(self.labels == cluster_id)[0].tolist()

    def get_noise_items(self) -> List[int]:
        """
        获取所有噪声点索引

        Returns:
            噪声点索引列表
        """
        return np.where(self.labels == -1)[0].tolist()


class BaseClusterAlgorithm(ABC):
    """
    聚类算法抽象基类

    所有具体聚类算法（KMeans、DBSCAN、HDBSCAN等）必须继承此类
    实现统一的聚类接口。

    Examples:
        >>> class MyClustering(BaseClusterAlgorithm):
        ...     def fit(self, embeddings):
        ...         # 实现聚类逻辑
        ...         return ClusterResult(labels=labels, n_clusters=n)
        ...
        ...     def predict(self, embedding):
        ...         # 实现预测逻辑
        ...         return cluster_id
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化聚类算法

        Args:
            config: 算法配置字典
        """
        self.config = config or {}
        self._is_fitted = False
        self._result: Optional[ClusterResult] = None

    @abstractmethod
    def fit(self, embeddings: np.ndarray) -> ClusterResult:
        """
        执行聚类

        Args:
            embeddings: 向量矩阵 (n_samples, n_features)

        Returns:
            ClusterResult: 聚类结果

        Raises:
            ValueError: 输入数据无效
            ClusteringError: 聚类过程出错
        """
        pass

    @abstractmethod
    def predict(self, embedding: np.ndarray) -> int:
        """
        预测单个样本所属簇

        Args:
            embedding: 单个向量 (n_features,)

        Returns:
            int: 簇标签，-1 表示噪声或无法分类

        Raises:
            RuntimeError: 模型尚未训练
        """
        pass

    def fit_predict(self, embeddings: np.ndarray) -> np.ndarray:
        """
        执行聚类并返回标签

        Args:
            embeddings: 向量矩阵

        Returns:
            np.ndarray: 簇标签数组
        """
        result = self.fit(embeddings)
        return result.labels

    def get_cluster_centers(self) -> Optional[np.ndarray]:
        """
        获取簇中心

        Returns:
            簇中心向量，如果算法不支持则返回None
        """
        if self._result and self._result.cluster_centers is not None:
            return self._result.cluster_centers
        return None

    def get_cluster_sizes(self) -> Optional[Dict[int, int]]:
        """
        获取每个簇的样本数量

        Returns:
            簇大小字典，如果尚未训练则返回None
        """
        if self._result:
            return self._result.cluster_sizes
        return None

    @property
    def is_fitted(self) -> bool:
        """检查模型是否已训练"""
        return self._is_fitted

    @property
    def n_clusters(self) -> int:
        """获取聚类数量"""
        if self._result:
            return self._result.n_clusters
        return 0

    def validate_embeddings(self, embeddings: np.ndarray) -> np.ndarray:
        """
        验证输入embeddings的有效性

        Args:
            embeddings: 输入向量矩阵

        Returns:
            验证后的向量矩阵

        Raises:
            ValueError: 输入数据无效
        """
        # 转换为numpy数组
        if not isinstance(embeddings, np.ndarray):
            embeddings = np.array(embeddings)

        # 检查维度
        if embeddings.ndim != 2:
            raise ValueError(f"Expected 2D array, got {embeddings.ndim}D")

        # 检查空数据
        if embeddings.shape[0] == 0:
            raise ValueError("Empty embeddings array")

        # 检查NaN和Inf
        if np.isnan(embeddings).any():
            raise ValueError("Embeddings contain NaN values")
        if np.isinf(embeddings).any():
            raise ValueError("Embeddings contain Inf values")

        return embeddings

    def compute_centroid(self, embeddings: np.ndarray, labels: np.ndarray, cluster_id: int) -> np.ndarray:
        """
        计算指定簇的中心向量

        Args:
            embeddings: 所有样本的向量矩阵
            labels: 簇标签
            cluster_id: 目标簇ID

        Returns:
            簇中心向量
        """
        mask = labels == cluster_id
        cluster_embeddings = embeddings[mask]
        return np.mean(cluster_embeddings, axis=0)

    def compute_all_centroids(self, embeddings: np.ndarray, labels: np.ndarray) -> Dict[int, np.ndarray]:
        """
        计算所有簇的中心向量

        Args:
            embeddings: 所有样本的向量矩阵
            labels: 簇标签

        Returns:
            簇ID到中心向量的映射
        """
        centroids = {}
        unique_labels = np.unique(labels)
        for label in unique_labels:
            if label != -1:  # 跳过噪声点
                centroids[int(label)] = self.compute_centroid(embeddings, labels, label)
        return centroids

    def get_representative_samples(
        self,
        embeddings: np.ndarray,
        labels: np.ndarray,
        cluster_id: int,
        n_samples: int = 3
    ) -> List[int]:
        """
        获取簇的代表性样本（距离中心最近的样本）

        Args:
            embeddings: 所有样本的向量矩阵
            labels: 簇标签
            cluster_id: 目标簇ID
            n_samples: 返回样本数量

        Returns:
            样本索引列表
        """
        mask = labels == cluster_id
        cluster_indices = np.where(mask)[0]
        cluster_embeddings = embeddings[mask]

        if len(cluster_indices) == 0:
            return []

        # 计算簇中心
        centroid = np.mean(cluster_embeddings, axis=0)

        # 计算每个样本到中心的距离
        distances = np.linalg.norm(cluster_embeddings - centroid, axis=1)

        # 返回距离最近的n个样本索引
        n_samples = min(n_samples, len(cluster_indices))
        nearest_indices = np.argsort(distances)[:n_samples]
        return cluster_indices[nearest_indices].tolist()


class ClusteringError(Exception):
    """聚类错误基类"""
    pass


class InsufficientDataError(ClusteringError):
    """数据不足错误"""
    pass


class AlgorithmNotFittedError(ClusteringError):
    """算法尚未训练错误"""
    pass
