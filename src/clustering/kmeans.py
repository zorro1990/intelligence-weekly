"""
KMeans Clustering Implementation

基于 sentence-transformers 和 scikit-learn KMeans 的聚类实现。
适用于需要固定聚类数量的场景（如周报需要6-8个主题）。
"""

import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sklearn.cluster import KMeans as SklearnKMeans
from sklearn.feature_extraction.text import TfidfVectorizer

try:
    from sentence_transformers import SentenceTransformer
    SENTENCE_TRANSFORMERS_AVAILABLE = True
except ImportError:
    SENTENCE_TRANSFORMERS_AVAILABLE = False

from src.clustering.base import BaseClusterAlgorithm, ClusterResult, ClusteringError
from src.models.clean_item import CleanItem


class KMeansClustering(BaseClusterAlgorithm):
    """
    KMeans 聚类实现

    使用 sentence-transformers 生成文本embedding，
    然后使用 scikit-learn 的 KMeans 进行聚类。

    Attributes:
        target_n_clusters: 目标聚类数量（默认6-8）
        model_name: sentence-transformers模型名称
        random_state: 随机种子
        max_iter: 最大迭代次数
        embedding_model: embedding模型实例
        kmeans_model: KMeans模型实例

    Examples:
        >>> clustering = KMeansClustering(n_clusters=6)
        >>> result = clustering.fit(embeddings)
        >>> labels = result.labels
    """

    # 默认模型配置
    DEFAULT_MODEL = "all-MiniLM-L6-v2"
    DEFAULT_N_CLUSTERS = 6
    MIN_N_CLUSTERS = 2
    MAX_N_CLUSTERS = 10

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化KMeans聚类

        Args:
            config: 配置字典，可包含:
                - n_clusters: 聚类数量 (2-10, 默认6)
                - model_name: embedding模型名称
                - random_state: 随机种子 (默认42)
                - max_iter: 最大迭代次数 (默认300)
                - n_init: 初始化次数 (默认10)
        """
        super().__init__(config)

        # 聚类参数
        requested_n_clusters = self.config.get("n_clusters", self.DEFAULT_N_CLUSTERS)
        self.target_n_clusters = max(
            self.MIN_N_CLUSTERS,
            min(self.MAX_N_CLUSTERS, requested_n_clusters),
        )

        # Embedding参数
        self.model_name = self.config.get("model_name", self.DEFAULT_MODEL)
        self.random_state = self.config.get("random_state", 42)
        self.max_iter = self.config.get("max_iter", 300)
        self.n_init = self.config.get("n_init", "auto")

        # 模型实例
        self._embedding_model: Optional[Any] = None
        self._kmeans_model: Optional[SklearnKMeans] = None

    def _get_embedding_model(self) -> Any:
        """
        获取或初始化embedding模型

        Returns:
            SentenceTransformer模型实例

        Raises:
            ImportError: sentence-transformers未安装
        """
        if not SENTENCE_TRANSFORMERS_AVAILABLE:
            raise ImportError(
                "sentence-transformers is required for KMeansClustering. "
                "Install with: pip install sentence-transformers"
            )

        if self._embedding_model is None:
            self._embedding_model = SentenceTransformer(self.model_name)

        return self._embedding_model

    def encode_texts(
        self,
        texts: List[str],
        batch_size: int = 32,
        show_progress: bool = False
    ) -> np.ndarray:
        """
        将文本编码为embedding向量

        Args:
            texts: 文本列表
            batch_size: 批处理大小
            show_progress: 是否显示进度条

        Returns:
            embedding矩阵 (n_samples, n_features)
        """
        model = self._get_embedding_model()

        # 清理文本
        cleaned_texts = [self._clean_text(t) for t in texts]

        # 生成embeddings
        embeddings = model.encode(
            cleaned_texts,
            batch_size=batch_size,
            show_progress_bar=show_progress,
            convert_to_numpy=True
        )

        return embeddings

    def _clean_text(self, text: str) -> str:
        """
        清理文本用于embedding

        Args:
            text: 原始文本

        Returns:
            清理后的文本
        """
        if not text:
            return ""

        # 移除多余空白
        text = re.sub(r"\s+", " ", text)
        # 移除特殊字符
        text = re.sub(r"[^\w\s\u4e00-\u9fff]", " ", text)
        return text.strip()

    def fit(self, embeddings: np.ndarray) -> ClusterResult:
        """
        执行KMeans聚类

        Args:
            embeddings: 向量矩阵 (n_samples, n_features)

        Returns:
            ClusterResult: 聚类结果

        Raises:
            ClusteringError: 聚类过程出错
        """
        embeddings = self.validate_embeddings(embeddings)

        n_samples = embeddings.shape[0]

        # 调整聚类数量不超过样本数
        n_clusters = min(self.target_n_clusters, n_samples)
        if n_clusters < 2:
            raise ClusteringError(f"Insufficient samples for clustering: {n_samples}")

        try:
            # 创建并训练KMeans模型
            self._kmeans_model = SklearnKMeans(
                n_clusters=n_clusters,
                random_state=self.random_state,
                max_iter=self.max_iter,
                n_init=self.n_init,
            )

            labels = self._kmeans_model.fit_predict(embeddings)

            # 构建结果
            result = ClusterResult(
                labels=labels,
                n_clusters=n_clusters,
                cluster_centers=self._kmeans_model.cluster_centers_,
                metadata={
                    "inertia": float(self._kmeans_model.inertia_),
                    "n_iter": int(self._kmeans_model.n_iter_),
                    "algorithm": "kmeans",
                    "model_name": self.model_name,
                }
            )

            self._result = result
            self._is_fitted = True

            return result

        except Exception as e:
            raise ClusteringError(f"KMeans clustering failed: {e}") from e

    def predict(self, embedding: np.ndarray) -> int:
        """
        预测单个样本所属簇

        Args:
            embedding: 单个向量 (n_features,)

        Returns:
            int: 簇标签

        Raises:
            AlgorithmNotFittedError: 模型尚未训练
        """
        if not self._is_fitted or self._kmeans_model is None:
            from src.clustering.base import AlgorithmNotFittedError
            raise AlgorithmNotFittedError("Model not fitted yet. Call fit() first.")

        # 确保是2D数组
        if embedding.ndim == 1:
            embedding = embedding.reshape(1, -1)

        return int(self._kmeans_model.predict(embedding)[0])

    def fit_from_items(
        self,
        items: List[CleanItem],
        use_title_only: bool = False,
        batch_size: int = 32
    ) -> Tuple[ClusterResult, np.ndarray]:
        """
        从CleanItem列表直接执行聚类

        Args:
            items: CleanItem列表
            use_title_only: 是否只使用标题进行聚类
            batch_size: embedding批处理大小

        Returns:
            (ClusterResult, embeddings) 聚类结果和embeddings
        """
        # 准备文本
        if use_title_only:
            texts = [item.title for item in items]
        else:
            texts = [
                f"{item.title} {item.content_text[:500]}"
                for item in items
            ]

        # 生成embeddings
        embeddings = self.encode_texts(texts, batch_size=batch_size)

        # 执行聚类
        result = self.fit(embeddings)

        return result, embeddings

    def extract_keywords_tfidf(
        self,
        items: List[CleanItem],
        labels: np.ndarray,
        cluster_id: int,
        top_k: int = 5
    ) -> List[str]:
        """
        使用TF-IDF提取簇的关键词

        Args:
            items: 所有CleanItem
            labels: 聚类标签
            cluster_id: 目标簇ID
            top_k: 返回关键词数量

        Returns:
            关键词列表
        """
        # 获取簇内items
        cluster_indices = np.where(labels == cluster_id)[0]
        cluster_items = [items[i] for i in cluster_indices]

        # 准备文本
        texts = [
            f"{item.title} {' '.join(item.keywords)}"
            for item in cluster_items
        ]

        if len(texts) == 0:
            return []

        try:
            # 使用TF-IDF
            vectorizer = TfidfVectorizer(
                max_features=100,
                stop_words="english",
                ngram_range=(1, 2),
                min_df=1,
                max_df=1.0
            )

            tfidf_matrix = vectorizer.fit_transform(texts)
            feature_names = vectorizer.get_feature_names_out()

            # 计算平均TF-IDF分数
            mean_scores = np.array(tfidf_matrix.mean(axis=0)).flatten()

            # 获取top-k关键词
            top_indices = mean_scores.argsort()[-top_k:][::-1]
            keywords = [feature_names[i] for i in top_indices]

            return keywords

        except Exception:
            # 回退到简单词频统计
            return self._extract_keywords_frequency(cluster_items, top_k)

    def _extract_keywords_frequency(
        self,
        items: List[CleanItem],
        top_k: int = 5
    ) -> List[str]:
        """
        基于词频提取关键词（回退方案）

        Args:
            items: CleanItem列表
            top_k: 返回关键词数量

        Returns:
            关键词列表
        """
        # 收集所有关键词
        all_keywords = []
        for item in items:
            all_keywords.extend(item.keywords)

        if not all_keywords:
            # 如果没有预提取的关键词，从标题提取
            for item in items:
                words = re.findall(r"[\u4e00-\u9fff]{2,}", item.title)
                all_keywords.extend(words)

        # 统计词频
        counter = Counter(all_keywords)
        most_common = counter.most_common(top_k)

        return [word for word, _ in most_common]

    def get_cluster_representative_title(
        self,
        items: List[CleanItem],
        labels: np.ndarray,
        cluster_id: int
    ) -> str:
        """
        获取簇的代表性标题（距离中心最近的item的标题）

        Args:
            items: 所有CleanItem
            labels: 聚类标签
            cluster_id: 目标簇ID

        Returns:
            代表性标题
        """
        from src.clustering.base import AlgorithmNotFittedError

        if not self._is_fitted:
            raise AlgorithmNotFittedError("Model not fitted yet.")

        # 获取簇内items的索引
        cluster_indices = np.where(labels == cluster_id)[0]

        if len(cluster_indices) == 0:
            return f"Cluster {cluster_id}"

        # 获取中心点
        centroid = self._kmeans_model.cluster_centers_[cluster_id]

        # 重新计算embeddings（简化处理，实际应该缓存）
        cluster_items = [items[i] for i in cluster_indices]
        texts = [f"{item.title} {item.content_text[:500]}" for item in cluster_items]
        embeddings = self.encode_texts(texts)

        # 找到距离中心最近的item
        distances = np.linalg.norm(embeddings - centroid, axis=1)
        nearest_idx = cluster_indices[np.argmin(distances)]

        return items[nearest_idx].title

    def compute_silhouette_score(self, embeddings: np.ndarray) -> Optional[float]:
        """
        计算轮廓系数（评估聚类质量）

        Args:
            embeddings: 向量矩阵

        Returns:
            轮廓系数，范围[-1, 1]，越接近1越好
        """
        if not self._is_fitted:
            return None

        try:
            from sklearn.metrics import silhouette_score
            return silhouette_score(embeddings, self._result.labels)
        except Exception:
            return None

    def get_cluster_statistics(self) -> Dict[str, Any]:
        """
        获取聚类统计信息

        Returns:
            统计信息字典
        """
        if not self._is_fitted or self._result is None:
            return {"status": "not_fitted"}

        stats = {
            "n_clusters": self._result.n_clusters,
            "total_samples": len(self._result.labels),
            "noise_count": self._result.noise_count,
            "cluster_sizes": self._result.cluster_sizes,
        }

        if self._result.metadata:
            stats.update({
                "inertia": self._result.metadata.get("inertia"),
                "n_iterations": self._result.metadata.get("n_iter"),
            })

        return stats
