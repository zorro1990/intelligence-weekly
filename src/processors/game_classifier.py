"""
游戏行业分类器模块

实现游戏行业五维度分类，基于关键词规则进行自动标注：
- competitor: 竞品动态（新品上线、版本更新、运营活动、财报）
- tech: 技术趋势（引擎、AI、云游戏）
- policy: 政策法规（版号、防沉迷、出海合规）
- market: 市场数据（榜单、收入、融资）
- sentiment: 玩家舆情（差评、退款、停服）
"""

import logging
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from src.models.clean_item import CleanItem

logger = logging.getLogger(__name__)


@dataclass
class GameDimensionResult:
    """
    游戏维度分类结果

    Attributes:
        competitor: 是否为竞品动态
        tech: 是否为技术趋势
        policy: 是否为政策法规
        market: 是否为市场数据
        sentiment: 是否为玩家舆情
        confidence: 各维度置信度
        matched_keywords: 匹配到的关键词
    """
    competitor: bool = False
    tech: bool = False
    policy: bool = False
    market: bool = False
    sentiment: bool = False
    confidence: Dict[str, float] = None
    matched_keywords: Dict[str, List[str]] = None

    def __post_init__(self):
        if self.confidence is None:
            self.confidence = {
                "competitor": 0.0,
                "tech": 0.0,
                "policy": 0.0,
                "market": 0.0,
                "sentiment": 0.0,
            }
        if self.matched_keywords is None:
            self.matched_keywords = {
                "competitor": [],
                "tech": [],
                "policy": [],
                "market": [],
                "sentiment": [],
            }

    def to_dict(self) -> Dict[str, any]:
        """转换为字典格式"""
        return {
            "competitor": self.competitor,
            "tech": self.tech,
            "policy": self.policy,
            "market": self.market,
            "sentiment": self.sentiment,
            "confidence": self.confidence,
            "matched_keywords": self.matched_keywords,
        }

    def get_primary_dimension(self) -> Optional[str]:
        """
        获取主要维度

        Returns:
            置信度最高的维度名称，如果没有则返回None
        """
        if not any([self.competitor, self.tech, self.policy, self.market, self.sentiment]):
            return None

        max_confidence = 0.0
        primary = None

        for dim, conf in self.confidence.items():
            if conf > max_confidence:
                max_confidence = conf
                primary = dim

        return primary


class GameIndustryClassifier:
    """
    游戏行业分类器

    基于关键词规则对游戏行业内容进行五维度分类：
    1. 竞品动态 (competitor): 新品上线、版本更新、运营活动、财报
    2. 技术趋势 (tech): 引擎、AI、云游戏
    3. 政策法规 (policy): 版号、防沉迷、出海合规
    4. 市场数据 (market): 榜单、收入、融资
    5. 玩家舆情 (sentiment): 差评、退款、停服

    Attributes:
        keywords: 各维度关键词字典
        weights: 关键词权重配置
        min_confidence: 最小置信度阈值

    Examples:
        >>> classifier = GameIndustryClassifier()
        >>> result = classifier.classify(item)
        >>> if result.competitor:
        ...     print("竞品动态内容")
        >>> print(f"主要维度: {result.get_primary_dimension()}")
    """

    # 竞品动态关键词
    COMPETITOR_KEYWORDS = {
        # 新品上线
        "新品", "上线", "发布", "公测", "首发", "开服", "开测", "预约",
        "new release", "launch", "beta", "alpha", "early access",
        "新作", "新游", "新游戏", "全新", "重磅", "大作",

        # 版本更新
        "更新", "版本", "补丁", "DLC", "资料片", "赛季", "通行证",
        "update", "patch", "version", "season", "battle pass",
        "改版", "重做", "重做", "优化", "调整", "平衡",

        # 运营活动
        "活动", "福利", "联动", "合作", "IP", "周年庆", "节日",
        "event", "collaboration", "crossover", "anniversary",
        "限时", "特惠", "折扣", "免费", "赠送", "奖励",

        # 财报业绩
        "财报", "营收", "收入", "利润", "业绩", "Q1", "Q2", "Q3", "Q4",
        "earnings", "revenue", "profit", "financial", "fiscal",
        "同比增长", "环比下降", "盈利能力", "市场份额",
    }

    # 技术趋势关键词
    TECH_KEYWORDS = {
        # 游戏引擎
        "引擎", "Unity", "Unreal", "UE4", "UE5", "自研引擎", "渲染",
        "engine", "rendering", "graphics", "shader", "ray tracing",
        "物理引擎", "粒子效果", "光照", "材质", "建模",

        # AI技术
        "AI", "人工智能", "机器学习", "深度学习", "神经网络",
        "artificial intelligence", "machine learning", "deep learning",
        "NPC AI", "程序化生成", "PCG", "AIGC", "生成式AI",
        "ChatGPT", "大模型", "LLM", "AI绘画", "AI配音",

        # 云游戏
        "云游戏", "云原生", "串流", "streaming", "cloud gaming",
        "云端", "云渲染", "云存档", "云同步",
        "5G", "低延迟", "边缘计算", "云服务器",

        # 其他技术
        "区块链", "NFT", "元宇宙", "Metaverse", "Web3",
        "VR", "AR", "MR", "XR", "虚拟现实", "增强现实",
        "跨平台", "多端互通", "移植", "优化", "性能",
    }

    # 政策法规关键词
    POLICY_KEYWORDS = {
        # 版号相关
        "版号", "审批", "版署", "出版署", "游戏版号", "进口版号",
        "license", "approval", "game license", "publishing license",
        "获批", "过审", "下发", "发放", "版号重启",

        # 防沉迷
        "防沉迷", "实名认证", "未成年人", "青少年", "健康系统",
        "anti-addiction", "minor protection", "age restriction",
        "游戏时长", "宵禁", "限玩", "家长监护",

        # 出海合规
        "出海", "全球化", "海外", "合规", "数据安全", "隐私",
        "global expansion", "compliance", "data privacy", "GDPR",
        "数据出境", "个人信息", "用户协议", "隐私政策",

        # 监管政策
        "监管", "政策", "法规", "规定", "通知", "整改",
        "regulation", "policy", "supervision", "crackdown",
        "内容审核", "自查", "下架", "停服", "整顿",
    }

    # 市场数据关键词
    MARKET_KEYWORDS = {
        # 榜单排名
        "榜单", "排名", "畅销榜", "下载榜", "Top", "排行榜",
        "chart", "ranking", "top grossing", "top download",
        "登顶", "榜首", "第一", "前三", "前十", "霸榜",

        # 收入数据
        "收入", "营收", "流水", "销售额", "GMV", "ARPU", "付费率",
        "revenue", "sales", "grossing", "monetization", "LTV",
        "日活", "DAU", "月活", "MAU", "留存率", "转化率",

        # 融资投资
        "融资", "投资", "估值", "IPO", "上市", "并购", "收购",
        "funding", "investment", "valuation", "acquisition", "merger",
        "天使轮", "A轮", "B轮", "C轮", "D轮", "战略投资",

        # 市场分析
        "市场", "行业", "趋势", "报告", "分析", "预测", "展望",
        "market", "industry", "trend", "report", "analysis", "forecast",
        "增长率", "市场规模", "市场份额", "竞争格局", "用户规模",
    }

    # 玩家舆情关键词
    SENTIMENT_KEYWORDS = {
        # 负面评价
        "差评", "吐槽", "争议", "负面", "批评", "质疑", "不满",
        "negative", "controversy", "criticism", "complaint", "backlash",
        "口碑", "评分", "评价", "反馈", "玩家反馈",

        # 退款维权
        "退款", "维权", "投诉", "举报", "起诉", "法律",
        "refund", "chargeback", "lawsuit", "legal action",
        "消费者权益", "虚假宣传", "欺诈", "欺骗",

        # 停服关服
        "停服", "关服", "停运", "下架", "退市", "终止",
        "shutdown", "closure", "sunset", "discontinued",
        "服务器关闭", "游戏停更", "项目取消", "团队解散",

        # 社区事件
        "炎上", "节奏", "风波", "事件", "丑闻", "爆料", "内幕",
        "boycott", "protest", "scandal", "leak", "drama",
        "玩家抗议", "社区", "论坛", "贴吧", "微博", "热搜",
    }

    # 维度权重配置
    DIMENSION_WEIGHTS = {
        "competitor": 1.0,
        "tech": 1.0,
        "policy": 1.0,
        "market": 1.0,
        "sentiment": 1.0,
    }

    # 源名称到维度的启发式映射（用于无关键词命中时兜底）
    SOURCE_HINTS = {
        "zhihu": "sentiment",
        "weibo": "sentiment",
        "wallstreetcn": "market",
        "rss:": "market",
    }

    # 标题关键词兜底映射
    FALLBACK_TITLE_HINTS = {
        "competitor": {"上线", "发布", "更新", "版本", "联动", "赛季"},
        "tech": {"ai", "引擎", "云游戏", "算法", "大模型", "技术"},
        "policy": {"版号", "监管", "政策", "合规", "防沉迷"},
        "market": {"财报", "营收", "榜", "排名", "融资", "收入", "市场"},
        "sentiment": {"差评", "争议", "吐槽", "退款", "停服", "热议"},
    }

    def __init__(
        self,
        min_confidence: float = 0.3,
        title_weight: float = 1.5,
        content_weight: float = 1.0
    ):
        """
        初始化游戏行业分类器

        Args:
            min_confidence: 最小置信度阈值
            title_weight: 标题权重（标题匹配的关键词权重更高）
            content_weight: 内容权重
        """
        self.min_confidence = min_confidence
        self.title_weight = title_weight
        self.content_weight = content_weight

        # 构建关键词映射
        self.keywords = {
            "competitor": self.COMPETITOR_KEYWORDS,
            "tech": self.TECH_KEYWORDS,
            "policy": self.POLICY_KEYWORDS,
            "market": self.MARKET_KEYWORDS,
            "sentiment": self.SENTIMENT_KEYWORDS,
        }

        # 编译正则表达式（用于性能优化）
        self._compile_patterns()

        logger.info(
            f"GameIndustryClassifier initialized with "
            f"min_confidence={min_confidence}"
        )

    def _compile_patterns(self) -> None:
        """编译关键词正则表达式模式"""
        self.patterns: Dict[str, List[Tuple[str, re.Pattern]]] = {}

        for dimension, keywords in self.keywords.items():
            patterns = []
            for keyword in keywords:
                # 使用单词边界匹配（支持中英文）
                pattern = re.compile(
                    re.escape(keyword),
                    re.IGNORECASE
                )
                patterns.append((keyword, pattern))
            self.patterns[dimension] = patterns

    def _extract_keywords(
        self,
        text: str,
        dimension: str
    ) -> List[Tuple[str, int]]:
        """
        从文本中提取指定维度的关键词

        Args:
            text: 输入文本
            dimension: 维度名称

        Returns:
            [(keyword, count), ...]
        """
        matches = []
        matched_keywords: Set[str] = set()

        for keyword, pattern in self.patterns[dimension]:
            if keyword in matched_keywords:
                continue

            count = len(pattern.findall(text))
            if count > 0:
                matches.append((keyword, count))
                matched_keywords.add(keyword)

        return matches

    def _calculate_dimension_score(
        self,
        title: str,
        content: str,
        dimension: str
    ) -> Tuple[float, List[str]]:
        """
        计算单个维度的得分

        Args:
            title: 标题文本
            content: 内容文本
            dimension: 维度名称

        Returns:
            (得分, 匹配到的关键词列表)
        """
        # 提取标题中的关键词
        title_matches = self._extract_keywords(title, dimension)
        title_score = sum(count for _, count in title_matches) * self.title_weight

        # 提取内容中的关键词
        content_matches = self._extract_keywords(content, dimension)
        content_score = sum(count for _, count in content_matches) * self.content_weight

        # 合并匹配的关键词
        all_matches = list(set(
            [kw for kw, _ in title_matches] + [kw for kw, _ in content_matches]
        ))

        # 计算总分（使用对数缩放避免长文本优势过大）
        total_score = title_score + content_score

        # 归一化到0-1范围（使用sigmoid-like函数）
        normalized_score = min(1.0, total_score / 5.0)

        return normalized_score, all_matches

    def classify(self, item: CleanItem) -> GameDimensionResult:
        """
        对数据项进行游戏行业五维度分类

        Args:
            item: 清洗后的数据项

        Returns:
            分类结果
        """
        result = GameDimensionResult()

        # 准备文本
        title = item.title.lower()
        content = item.content_text.lower()

        # 计算各维度得分
        dimensions = ["competitor", "tech", "policy", "market", "sentiment"]

        for dimension in dimensions:
            score, keywords = self._calculate_dimension_score(title, content, dimension)
            result.confidence[dimension] = round(score, 3)
            result.matched_keywords[dimension] = keywords

            # 判断是否属于该维度
            if score >= self.min_confidence:
                setattr(result, dimension, True)

        # 如果没有维度命中，做一次可解释兜底，避免 category 为空
        self._apply_fallback_dimension(item, result)

        logger.debug(
            f"Classification result for {item.uuid}: "
            f"competitor={result.competitor}({result.confidence['competitor']:.2f}), "
            f"tech={result.tech}({result.confidence['tech']:.2f}), "
            f"policy={result.policy}({result.confidence['policy']:.2f}), "
            f"market={result.market}({result.confidence['market']:.2f}), "
            f"sentiment={result.sentiment}({result.confidence['sentiment']:.2f})"
        )

        return result

    def _apply_fallback_dimension(self, item: CleanItem, result: GameDimensionResult) -> None:
        """Apply fallback dimension when no dimension passed the confidence threshold."""
        if any([result.competitor, result.tech, result.policy, result.market, result.sentiment]):
            return

        fallback_dim = self._infer_fallback_dimension(item, result)
        if not fallback_dim:
            return

        setattr(result, fallback_dim, True)
        result.confidence[fallback_dim] = max(result.confidence.get(fallback_dim, 0.0), 0.2)
        if "fallback" not in result.matched_keywords[fallback_dim]:
            result.matched_keywords[fallback_dim].append("fallback")

    def _infer_fallback_dimension(
        self,
        item: CleanItem,
        result: GameDimensionResult,
    ) -> Optional[str]:
        """
        Infer a primary dimension when keywords are sparse.

        优先级：
        1) 标题启发词
        2) source_name 提示
        3) 弱信号最大置信度
        4) 默认 market
        """
        title = (item.title or "").lower()
        source_name = (item.source_name or "").lower()

        for dim, hints in self.FALLBACK_TITLE_HINTS.items():
            if any(hint in title for hint in hints):
                return dim

        for source_hint, dim in self.SOURCE_HINTS.items():
            if source_hint in source_name:
                return dim

        best_dim = max(result.confidence.items(), key=lambda kv: kv[1])[0]
        if result.confidence.get(best_dim, 0.0) > 0:
            return best_dim

        return "market"

    def classify_batch(
        self,
        items: List[CleanItem]
    ) -> List[GameDimensionResult]:
        """
        批量分类

        Args:
            items: 数据项列表

        Returns:
            分类结果列表
        """
        results = []
        for item in items:
            result = self.classify(item)
            results.append(result)

            # 更新item的game_dimensions字段
            item.game_dimensions = result.to_dict()

        logger.info(f"Classified {len(items)} items")
        return results

    def get_dimension_stats(
        self,
        results: List[GameDimensionResult]
    ) -> Dict[str, int]:
        """
        获取分类统计信息

        Args:
            results: 分类结果列表

        Returns:
            各维度数量统计
        """
        stats = {
            "competitor": 0,
            "tech": 0,
            "policy": 0,
            "market": 0,
            "sentiment": 0,
            "total": len(results),
        }

        for result in results:
            if result.competitor:
                stats["competitor"] += 1
            if result.tech:
                stats["tech"] += 1
            if result.policy:
                stats["policy"] += 1
            if result.market:
                stats["market"] += 1
            if result.sentiment:
                stats["sentiment"] += 1

        return stats

    def add_custom_keywords(
        self,
        dimension: str,
        keywords: List[str]
    ) -> None:
        """
        添加自定义关键词

        Args:
            dimension: 维度名称
            keywords: 关键词列表
        """
        if dimension not in self.keywords:
            raise ValueError(f"Unknown dimension: {dimension}")

        self.keywords[dimension].update(keywords)
        self._compile_patterns()

        logger.info(f"Added {len(keywords)} custom keywords to dimension: {dimension}")
