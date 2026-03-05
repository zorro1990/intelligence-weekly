"""
Cluster Engine

聚类引擎主类，提供统一的聚类入口，支持多种算法自动选择和变化点追踪。
"""

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple, Type
from uuid import uuid4

import numpy as np

from src.clustering.base import BaseClusterAlgorithm, ClusterResult, ClusteringError, AlgorithmNotFittedError
from src.clustering.heat import HeatCalculator, HeatFactors
from src.clustering.kmeans import KMeansClustering
from src.clustering.keyword import KeywordClustering
from src.models.clean_item import CleanItem
from src.models.cluster import Cluster

logger = logging.getLogger(__name__)


class ClusterEngine:
    """
    聚类引擎

    统一入口，支持自动选择算法、热度计算、变化点追踪等功能。

    Attributes:
        algorithm: 当前使用的聚类算法
        heat_calculator: 热度计算器
        config: 配置字典

    Examples:
        >>> engine = ClusterEngine(algorithm="kmeans", n_clusters=6)
        >>> clusters = engine.cluster(items)
        >>> clusters_with_heat = engine.calculate_heat(clusters, items)
    """

    # 支持的算法映射
    ALGORITHMS = {
        "kmeans": KMeansClustering,
        "keyword": KeywordClustering,
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化聚类引擎

        Args:
            config: 配置字典，可包含:
                - algorithm: 算法名称 (kmeans/keyword/auto)
                - n_clusters: KMeans聚类数量 (默认6)
                - keyword_rules: 关键词规则
                - auto_select_threshold: 自动选择算法的item数量阈值
                - heat_config: 热度计算器配置
        """
        self.config = config or {}
        self.algorithm_name = self.config.get("algorithm", "auto")
        self.n_clusters = self.config.get("n_clusters", 6)
        self.auto_select_threshold = self.config.get("auto_select_threshold", 50)

        # 初始化热度计算器
        heat_config = self.config.get("heat_config", {})
        self.heat_calculator = HeatCalculator(heat_config)

        # 算法实例（延迟初始化）
        self._algorithm: Optional[BaseClusterAlgorithm] = None
        self._last_result: Optional[ClusterResult] = None
        self._last_embeddings: Optional[np.ndarray] = None

        # 历史聚类数据（用于变化点追踪）
        self._previous_clusters: Optional[List[Cluster]] = None
        self._previous_items: Optional[List[CleanItem]] = None

    def _get_algorithm(self, items_count: int) -> BaseClusterAlgorithm:
        """
        获取或创建聚类算法实例

        Args:
            items_count: 待聚类item数量

        Returns:
            聚类算法实例
        """
        # 自动选择算法
        if self.algorithm_name == "auto":
            if items_count < self.auto_select_threshold:
                logger.info(f"Auto-selected keyword clustering for {items_count} items")
                return KeywordClustering(self.config.get("keyword_rules"))
            else:
                logger.info(f"Auto-selected kmeans clustering for {items_count} items")
                return KMeansClustering({
                    "n_clusters": self.n_clusters,
                    **self.config
                })

        # 指定算法
        if self.algorithm_name not in self.ALGORITHMS:
            raise ValueError(f"Unknown algorithm: {self.algorithm_name}")

        algo_class = self.ALGORITHMS[self.algorithm_name]
        return algo_class(self.config)

    def cluster(
        self,
        items: List[CleanItem],
        embeddings: Optional[np.ndarray] = None,
        reference_time: Optional[datetime] = None
    ) -> List[Cluster]:
        """
        执行聚类

        Args:
            items: 待聚类的CleanItem列表
            embeddings: 预计算的embeddings（可选）
            reference_time: 参考时间（用于热度计算）

        Returns:
            Cluster列表

        Raises:
            ClusteringError: 聚类过程出错
            ValueError: 输入数据无效
        """
        if not items:
            logger.warning("Empty items list provided for clustering")
            return []

        if reference_time is None:
            reference_time = datetime.utcnow()

        logger.info(f"Starting clustering for {len(items)} items")

        # 获取算法实例
        self._algorithm = self._get_algorithm(len(items))

        try:
            # 执行聚类
            result = self._run_clustering_with_algorithm(items, embeddings)

            self._last_result = result

            # 构建Cluster对象
            clusters = self._build_clusters(items, result, reference_time)

            logger.info(f"Clustering completed: {len(clusters)} clusters")
            return clusters

        except Exception as e:
            logger.error(f"Clustering failed: {e}")
            raise ClusteringError(f"Clustering failed: {e}") from e

    def _run_clustering_with_algorithm(
        self,
        items: List[CleanItem],
        embeddings: Optional[np.ndarray],
    ) -> ClusterResult:
        """
        按当前算法执行聚类，并在 auto 模式下提供依赖缺失兜底。
        """
        try:
            if isinstance(self._algorithm, KMeansClustering):
                if embeddings is not None:
                    result = self._algorithm.fit(embeddings)
                    self._last_embeddings = embeddings
                else:
                    result, embeddings = self._algorithm.fit_from_items(items)
                    self._last_embeddings = embeddings
                return result

            if isinstance(self._algorithm, KeywordClustering):
                self._last_embeddings = None
                return self._algorithm.fit_from_items(items)

            if embeddings is None:
                raise ValueError(f"Algorithm {self.algorithm_name} requires embeddings")
            self._last_embeddings = embeddings
            return self._algorithm.fit(embeddings)
        except ImportError as exc:
            # auto 模式下，kmeans 常见因为 sentence-transformers 缺失失败；
            # 直接降级 keyword，保障链路可用性。
            if self.algorithm_name == "auto" and isinstance(self._algorithm, KMeansClustering):
                logger.warning(
                    "KMeans dependencies unavailable in auto mode, fallback to keyword clustering: %s",
                    exc,
                )
                self._algorithm = KeywordClustering(self.config.get("keyword_rules"))
                self._last_embeddings = None
                return self._algorithm.fit_from_items(items)
            raise

    def _build_clusters(
        self,
        items: List[CleanItem],
        result: ClusterResult,
        reference_time: datetime
    ) -> List[Cluster]:
        """
        根据聚类结果构建Cluster对象

        Args:
            items: CleanItem列表
            result: 聚类结果
            reference_time: 参考时间

        Returns:
            Cluster对象列表
        """
        clusters = []
        labels = result.labels

        # 获取所有有效簇标签（排除噪声-1）
        unique_labels = sorted(set(labels) - {-1})

        for cluster_id in unique_labels:
            # 获取簇内items
            cluster_indices = np.where(labels == cluster_id)[0]
            cluster_items = [items[i] for i in cluster_indices]

            if not cluster_items:
                continue

            # 提取主题关键词
            topic_keywords = self._extract_topic_keywords(
                cluster_items, cluster_id, result
            )

            # 获取代表性标题
            representative_title = self._get_representative_title(
                cluster_items, cluster_id
            )

            # 计算来源分布
            source_dist = self.heat_calculator.get_source_distribution(cluster_items)

            # 计算热度
            heat_score, heat_factors = self.heat_calculator.calculate(
                cluster_items, reference_time
            )

            # 获取簇中心
            centroid = None
            if result.cluster_centers is not None and cluster_id < len(result.cluster_centers):
                centroid = result.cluster_centers[cluster_id].tolist()

            # 创建Cluster对象
            cluster = Cluster.from_items(
                items=cluster_items,
                cluster_id=str(uuid4()),
                topic_keywords=topic_keywords,
                representative_title=representative_title,
                centroid=centroid,
                heat_score=heat_score,
                heat_factors=heat_factors.to_dict(),
            )
            cluster.source_distribution = source_dist

            clusters.append(cluster)

        # 按热度排序
        clusters.sort(key=lambda x: x.heat_score, reverse=True)

        return clusters

    def _extract_topic_keywords(
        self,
        cluster_items: List[CleanItem],
        cluster_id: int,
        result: ClusterResult
    ) -> List[str]:
        """
        提取主题关键词

        Args:
            cluster_items: 簇内items
            cluster_id: 簇ID
            result: 聚类结果

        Returns:
            关键词列表
        """
        # 根据算法类型选择提取方式
        if isinstance(self._algorithm, KMeansClustering):
            # 获取所有items和labels
            all_items = cluster_items  # 简化处理
            labels = np.array([cluster_id] * len(cluster_items))
            return self._algorithm.extract_keywords_tfidf(
                all_items, labels, cluster_id, top_k=5
            )
        elif isinstance(self._algorithm, KeywordClustering):
            return self._algorithm.get_cluster_keywords(cluster_id)
        else:
            # 默认使用词频统计
            all_keywords = []
            for item in cluster_items:
                all_keywords.extend(item.keywords)
            from collections import Counter
            most_common = Counter(all_keywords).most_common(5)
            return [word for word, _ in most_common]

    def _get_representative_title(
        self,
        cluster_items: List[CleanItem],
        cluster_id: int
    ) -> str:
        """
        获取代表性标题

        Args:
            cluster_items: 簇内items
            cluster_id: 簇ID

        Returns:
            代表性标题
        """
        if isinstance(self._algorithm, KeywordClustering):
            return self._algorithm.get_cluster_name(cluster_id)

        # 默认使用热度最高的item标题
        if not cluster_items:
            return f"Cluster {cluster_id}"

        # 选择质量评分最高的item的标题
        best_item = max(cluster_items, key=lambda x: x.quality_score)
        return best_item.title

    def calculate_heat(
        self,
        clusters: List[Cluster],
        items_map: Dict[str, CleanItem],
        reference_time: Optional[datetime] = None
    ) -> List[Cluster]:
        """
        计算并更新聚类热度

        Args:
            clusters: Cluster列表
            items_map: item_uuid到CleanItem的映射
            reference_time: 参考时间

        Returns:
            更新后的Cluster列表
        """
        if reference_time is None:
            reference_time = datetime.utcnow()

        for cluster in clusters:
            # 获取簇内items
            cluster_items = [
                items_map[uuid] for uuid in cluster.item_uuids
                if uuid in items_map
            ]

            if cluster_items:
                heat_score, heat_factors = self.heat_calculator.calculate(
                    cluster_items, reference_time
                )
                cluster.heat_score = heat_score
                cluster.heat_factors = heat_factors.to_dict()

        return clusters

    def track_changes(
        self,
        current_clusters: List[Cluster],
        previous_clusters: Optional[List[Cluster]] = None,
        similarity_threshold: float = 0.5
    ) -> List[Cluster]:
        """
        追踪聚类变化点

        对比当前聚类与上周聚类，标记变化趋势。

        Args:
            current_clusters: 当前聚类列表
            previous_clusters: 上周聚类列表（可选，使用内部缓存）
            similarity_threshold: 判定为同一主题的相似度阈值

        Returns:
            更新后的Cluster列表
        """
        if previous_clusters is None:
            previous_clusters = self._previous_clusters

        if not previous_clusters:
            # 无历史数据，全部标记为NEW
            for cluster in current_clusters:
                cluster.change_marker = "NEW"
                cluster.prev_week_heat = None
                cluster.heat_change_ratio = None
            return current_clusters

        # 计算聚类相似度并匹配
        matched_pairs = self._match_clusters(
            current_clusters, previous_clusters, similarity_threshold
        )

        # 更新变化标记
        for current_cluster, prev_cluster in matched_pairs:
            if prev_cluster is None:
                # 新出现的聚类
                current_cluster.change_marker = "NEW"
                current_cluster.prev_week_heat = None
                current_cluster.heat_change_ratio = None
            else:
                # 已有聚类，计算变化
                current_cluster.prev_week_heat = prev_cluster.heat_score
                current_cluster.update_change_marker(
                    prev_cluster.heat_score,
                    new_threshold=0.8,
                    up_threshold=0.3,
                    down_threshold=-0.3
                )

        return current_clusters

    def _match_clusters(
        self,
        current_clusters: List[Cluster],
        previous_clusters: List[Cluster],
        threshold: float
    ) -> List[Tuple[Cluster, Optional[Cluster]]]:
        """
        匹配当前聚类与历史聚类

        Args:
            current_clusters: 当前聚类
            previous_clusters: 历史聚类
            threshold: 相似度阈值

        Returns:
            (当前聚类, 匹配的历史聚类或None) 列表
        """
        matched = []
        prev_matched = set()

        for current in current_clusters:
            best_match = None
            best_similarity = 0.0

            for prev in previous_clusters:
                if prev.id in prev_matched:
                    continue

                similarity = self._compute_cluster_similarity(current, prev)
                if similarity > best_similarity:
                    best_similarity = similarity
                    best_match = prev

            if best_similarity >= threshold:
                matched.append((current, best_match))
                prev_matched.add(best_match.id)
            else:
                matched.append((current, None))

        return matched

    def _compute_cluster_similarity(self, cluster1: Cluster, cluster2: Cluster) -> float:
        """
        计算两个聚类的相似度

        基于关键词重叠和item重叠计算。

        Args:
            cluster1: 聚类1
            cluster2: 聚类2

        Returns:
            相似度分数 (0-1)
        """
        # 关键词相似度
        keywords1 = set(cluster1.topic_keywords)
        keywords2 = set(cluster2.topic_keywords)

        if keywords1 and keywords2:
            keyword_overlap = len(keywords1 & keywords2) / len(keywords1 | keywords2)
        else:
            keyword_overlap = 0.0

        # Item重叠相似度
        items1 = set(cluster1.item_uuids)
        items2 = set(cluster2.item_uuids)

        if items1 and items2:
            item_overlap = len(items1 & items2) / len(items1 | items2)
        else:
            item_overlap = 0.0

        # 加权平均
        similarity = keyword_overlap * 0.6 + item_overlap * 0.4

        return similarity

    def set_previous_clusters(self, clusters: List[Cluster], items: List[CleanItem]) -> None:
        """
        设置历史聚类数据（用于变化点追踪）

        Args:
            clusters: 历史聚类列表
            items: 历史items
        """
        self._previous_clusters = clusters
        self._previous_items = items

    def get_cluster_statistics(self) -> Dict[str, Any]:
        """
        获取聚类统计信息

        Returns:
            统计信息字典
        """
        if self._last_result is None:
            return {"status": "not_clustered"}

        stats = {
            "algorithm": self.algorithm_name,
            "n_clusters": self._last_result.n_clusters,
            "total_items": len(self._last_result.labels),
            "cluster_sizes": self._last_result.cluster_sizes,
        }

        if self._last_result.metadata:
            stats["metadata"] = self._last_result.metadata

        return stats

    def get_algorithm_info(self) -> Dict[str, Any]:
        """
        获取当前算法信息

        Returns:
            算法信息字典
        """
        info = {
            "algorithm_name": self.algorithm_name,
            "n_clusters": self.n_clusters,
            "available_algorithms": list(self.ALGORITHMS.keys()),
        }

        if self._algorithm:
            info["current_algorithm"] = type(self._algorithm).__name__
            info["is_fitted"] = self._algorithm.is_fitted

        return info

    def predict(self, item: CleanItem, embedding: Optional[np.ndarray] = None) -> int:
        """
        预测单个样本所属簇

        用于对新数据项进行聚类预测，需要模型已经训练（fit）。

        Args:
            item: 待预测的 CleanItem
            embedding: 预计算的 embedding（可选，用于 KMeans）

        Returns:
            预测的簇标签（cluster_id）

        Raises:
            AlgorithmNotFittedError: 模型尚未训练
            ClusteringError: 预测过程出错

        Example:
            >>> engine = ClusterEngine(algorithm="kmeans")
            >>> clusters = engine.cluster(items)  # 先训练
            >>> new_cluster_id = engine.predict(new_item, embedding)
        """
        if self._algorithm is None:
            raise AlgorithmNotFittedError("Model has not been fitted yet. Call cluster() first.")

        if not self._algorithm.is_fitted:
            raise AlgorithmNotFittedError("Algorithm is not fitted.")

        try:
            # KMeans 算法需要 embedding 进行预测
            if isinstance(self._algorithm, KMeansClustering):
                if embedding is None:
                    # 尝试从 item 获取 embedding 或重新计算
                    if hasattr(item, 'embedding') and item.embedding is not None:
                        embedding = np.array(item.embedding)
                    else:
                        raise ValueError("KMeans prediction requires embedding. Please provide embedding or use keyword clustering.")
                return self._algorithm.predict(embedding)

            # Keyword 算法基于关键词匹配
            elif isinstance(self._algorithm, KeywordClustering):
                return self._algorithm.predict(item)

            # 其他算法不支持 predict
            else:
                raise ClusteringError(f"Prediction not supported for algorithm: {type(self._algorithm).__name__}")

        except Exception as e:
            logger.error(f"Prediction failed: {e}")
            raise ClusteringError(f"Failed to predict cluster: {e}") from e

    def predict_batch(self, items: List[CleanItem], embeddings: Optional[np.ndarray] = None) -> List[int]:
        """
        批量预测样本所属簇

        Args:
            items: 待预测的 CleanItem 列表
            embeddings: 预计算的 embeddings（可选）

        Returns:
            预测的簇标签列表

        Raises:
            AlgorithmNotFittedError: 模型尚未训练
        """
        if self._algorithm is None:
            raise AlgorithmNotFittedError("Model has not been fitted yet.")

        results = []
        for i, item in enumerate(items):
            emb = embeddings[i] if embeddings is not None and i < len(embeddings) else None
            try:
                cluster_id = self.predict(item, emb)
                results.append(cluster_id)
            except Exception as e:
                logger.warning(f"Failed to predict for item {item.uuid}: {e}")
                results.append(-1)  # 标记为未分类

        return results
