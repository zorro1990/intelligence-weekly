"""
Keyword-based Clustering Implementation

基于关键词规则的轻量级聚类实现。
不需要embedding，适用于快速聚类和资源受限场景。
"""

import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

from src.clustering.base import BaseClusterAlgorithm, ClusterResult, ClusteringError
from src.models.clean_item import CleanItem


class KeywordClustering(BaseClusterAlgorithm):
    """
    关键词规则聚类实现

    基于预定义关键词规则或自动关键词匹配进行分组。
    轻量级，不需要embedding模型。

    Attributes:
        keyword_rules: 关键词规则字典 {category: [keywords]}
        min_match_ratio: 最小匹配比例阈值
        auto_extract: 是否自动提取关键词
        case_sensitive: 是否区分大小写

    Examples:
        >>> rules = {
        ...     "AI技术": ["人工智能", "AI", "大模型", "机器学习"],
        ...     "游戏发行": ["发行", "上线", "公测", "版本更新"]
        ... }
        >>> clustering = KeywordClustering(keyword_rules=rules)
        >>> result = clustering.fit_from_items(items)
    """

    # 默认游戏行业关键词规则
    DEFAULT_RULES = {
        "AI技术": ["人工智能", "AI", "大模型", "机器学习", "深度学习", "AIGC", "生成式AI", "ChatGPT", "LLM"],
        "游戏发行": ["发行", "上线", "公测", "版本更新", "新游", "首发", "定档", "预约"],
        "竞品动态": ["腾讯", "网易", "米哈游", "字节", "朝夕光年", "完美世界", "莉莉丝", "鹰角"],
        "政策监管": ["版号", "监管", "政策", "法规", "未成年人", "防沉迷", "广电总局", "文化部"],
        "市场趋势": ["市场", "行业", "趋势", "报告", "数据", "增长", "下滑", "份额"],
        "技术动态": ["引擎", "渲染", "物理", "图形", "性能", "优化", "Unity", "Unreal", "UE5"],
        "投融资": ["融资", "投资", "并购", "收购", "IPO", "上市", "估值", "独角兽"],
        "社媒舆情": ["口碑", "评价", "讨论", "热度", "舆情", "社区", "论坛", "微博"],
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化关键词聚类

        Args:
            config: 配置字典，可包含:
                - keyword_rules: 自定义关键词规则
                - min_match_ratio: 最小匹配比例 (0-1, 默认0.3)
                - auto_extract: 是否自动提取未匹配项的关键词 (默认True)
                - case_sensitive: 是否区分大小写 (默认False)
                - default_category: 未匹配项的默认分类名称
        """
        super().__init__(config)

        # 关键词规则
        self.keyword_rules = self.config.get("keyword_rules", self.DEFAULT_RULES.copy())
        self.min_match_ratio = self.config.get("min_match_ratio", 0.3)
        self.auto_extract = self.config.get("auto_extract", True)
        self.case_sensitive = self.config.get("case_sensitive", False)
        self.default_category = self.config.get("default_category", "其他")

        # 内部状态
        self._category_map: Dict[int, str] = {}  # label -> category name
        self._item_categories: List[str] = []  # 每个item的分类

    def _preprocess_text(self, text: str) -> str:
        """
        预处理文本

        Args:
            text: 原始文本

        Returns:
            处理后的文本
        """
        if not self.case_sensitive:
            text = text.lower()
        # 移除多余空白
        text = re.sub(r"\s+", " ", text)
        return text

    def _match_keywords(self, text: str, keywords: List[str]) -> int:
        """
        计算文本匹配关键词数量

        Args:
            text: 待匹配文本
            keywords: 关键词列表

        Returns:
            匹配数量
        """
        text = self._preprocess_text(text)
        match_count = 0

        for keyword in keywords:
            keyword_pattern = self._preprocess_text(keyword)
            # 支持多词关键词的模糊匹配
            if keyword_pattern in text:
                match_count += 1

        return match_count

    def _classify_item(self, item: CleanItem) -> Tuple[str, float]:
        """
        对单个item进行分类

        Args:
            item: CleanItem

        Returns:
            (category, match_score) 分类和匹配分数
        """
        # 准备文本（标题 + 关键词 + 内容摘要）
        text_parts = [item.title]
        text_parts.extend(item.keywords)
        if item.content_text:
            text_parts.append(item.content_text[:200])  # 前200字符
        text = " ".join(text_parts)

        best_category = self.default_category
        best_score = 0.0

        # 遍历所有规则
        for category, keywords in self.keyword_rules.items():
            if not keywords:
                continue

            match_count = self._match_keywords(text, keywords)
            match_ratio = match_count / len(keywords)

            # 使用匹配数量和比例的综合分数
            score = match_count * 0.7 + match_ratio * 0.3

            if score > best_score and match_ratio >= self.min_match_ratio:
                best_score = score
                best_category = category

        return best_category, best_score

    def fit(self, embeddings: np.ndarray) -> ClusterResult:
        """
        执行聚类（关键词聚类不使用embeddings，但为了接口统一保留）

        Args:
            embeddings: 不使用，仅为了保持接口一致

        Returns:
            ClusterResult: 聚类结果

        Raises:
            ClusteringError: 聚类过程出错
        """
        # 关键词聚类不需要embeddings，但如果有items需要先调用fit_from_items
        if not self._item_categories:
            raise ClusteringError(
                "KeywordClustering requires items to be classified. "
                "Use fit_from_items() instead of fit()."
            )

        return self._build_result()

    def fit_from_items(self, items: List[CleanItem]) -> ClusterResult:
        """
        从CleanItem列表执行关键词聚类

        Args:
            items: CleanItem列表

        Returns:
            ClusterResult: 聚类结果
        """
        if not items:
            raise ClusteringError("Cannot cluster empty items list")

        # 对每个item进行分类
        self._item_categories = []
        category_items: Dict[str, List[int]] = defaultdict(list)

        for idx, item in enumerate(items):
            category, score = self._classify_item(item)
            self._item_categories.append(category)
            category_items[category].append(idx)

        # 为每个分类分配label
        unique_categories = list(category_items.keys())
        self._category_map = {i: cat for i, cat in enumerate(unique_categories)}

        # 创建labels数组
        labels = np.zeros(len(items), dtype=int)
        for label, category in self._category_map.items():
            for idx in category_items[category]:
                labels[idx] = label

        self._labels = labels
        self._is_fitted = True

        return self._build_result()

    def _build_result(self) -> ClusterResult:
        """构建聚类结果"""
        if not hasattr(self, '_labels'):
            raise ClusteringError("No labels generated")

        # 统计每个簇的大小
        unique, counts = np.unique(self._labels, return_counts=True)
        cluster_sizes = dict(zip(unique.tolist(), counts.tolist()))

        return ClusterResult(
            labels=self._labels,
            n_clusters=len(unique),
            cluster_sizes=cluster_sizes,
            noise_count=0,
            metadata={
                "algorithm": "keyword",
                "category_map": self._category_map,
                "keyword_rules": self.keyword_rules,
            }
        )

    def predict(self, embedding: np.ndarray) -> int:
        """
        预测单个样本所属簇（关键词聚类不支持）

        Args:
            embedding: 不使用

        Returns:
            总是返回-1（不支持预测）

        Raises:
            NotImplementedError: 关键词聚类不支持predict
        """
        # 关键词聚类需要原始文本，无法仅通过embedding预测
        raise NotImplementedError(
            "KeywordClustering does not support predict(). "
            "Use classify_item() for single item classification."
        )

    def classify_item(self, item: CleanItem) -> Tuple[str, float]:
        """
        对单个item进行分类

        Args:
            item: CleanItem

        Returns:
            (category, match_score) 分类和匹配分数
        """
        return self._classify_item(item)

    def get_cluster_keywords(self, cluster_id: int) -> List[str]:
        """
        获取指定簇的关键词

        Args:
            cluster_id: 簇ID

        Returns:
            关键词列表
        """
        if cluster_id not in self._category_map:
            return []

        category = self._category_map[cluster_id]
        return self.keyword_rules.get(category, [])

    def get_cluster_name(self, cluster_id: int) -> str:
        """
        获取簇名称（分类名称）

        Args:
            cluster_id: 簇ID

        Returns:
            分类名称
        """
        return self._category_map.get(cluster_id, f"Cluster {cluster_id}")

    def extract_cluster_keywords_from_items(
        self,
        items: List[CleanItem],
        labels: np.ndarray,
        cluster_id: int,
        top_k: int = 5
    ) -> List[str]:
        """
        从簇内items提取高频关键词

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

        # 收集所有关键词
        all_keywords = []
        for idx in cluster_indices:
            all_keywords.extend(items[idx].keywords)

        # 统计词频
        counter = Counter(all_keywords)
        most_common = counter.most_common(top_k)

        return [word for word, _ in most_common]

    def add_keyword_rule(self, category: str, keywords: List[str]) -> None:
        """
        添加关键词规则

        Args:
            category: 分类名称
            keywords: 关键词列表
        """
        if category in self.keyword_rules:
            # 合并关键词，去重
            existing = set(self.keyword_rules[category])
            existing.update(keywords)
            self.keyword_rules[category] = list(existing)
        else:
            self.keyword_rules[category] = keywords

    def remove_keyword_rule(self, category: str) -> bool:
        """
        移除关键词规则

        Args:
            category: 分类名称

        Returns:
            是否成功移除
        """
        if category in self.keyword_rules:
            del self.keyword_rules[category]
            return True
        return False

    def get_classification_distribution(self) -> Dict[str, int]:
        """
        获取分类分布统计

        Returns:
            {category: count} 字典
        """
        if not self._item_categories:
            return {}

        return dict(Counter(self._item_categories))

    def auto_expand_rules(
        self,
        items: List[CleanItem],
        min_freq: int = 3,
        top_n: int = 10
    ) -> Dict[str, List[str]]:
        """
        基于未分类items自动扩展关键词规则

        Args:
            items: CleanItem列表
            min_freq: 最小出现频率
            top_n: 每个分类提取的关键词数量

        Returns:
            建议的新规则
        """
        # 找到未分类的items
        uncategorized_items = [
            item for item in items
            if self._classify_item(item)[0] == self.default_category
        ]

        if len(uncategorized_items) < min_freq:
            return {}

        # 提取高频关键词
        all_keywords = []
        for item in uncategorized_items:
            all_keywords.extend(item.keywords)

        counter = Counter(all_keywords)
        suggestions = counter.most_common(top_n)

        return {
            "suggested_keywords": [word for word, _ in suggestions],
            "uncategorized_count": len(uncategorized_items),
        }
