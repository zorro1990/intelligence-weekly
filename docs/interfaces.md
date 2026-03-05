# 情报周报系统接口契约定义

## 1. 抽象基类定义

### 1.1 BaseSourceReader

```python
from abc import ABC, abstractmethod
from typing import Iterator, Optional, Dict, Any
from datetime import datetime

class BaseSourceReader(ABC):
    """
    数据源读取器抽象基类

    所有具体数据源（TrendRadar、RSS、API等）必须继承此类
    实现统一的数据采集接口
    """

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.source_name = config.get('name', 'unknown')
        self.source_weight = config.get('weight', 1.0)

    @abstractmethod
    def connect(self) -> bool:
        """
        建立与数据源的连接

        Returns:
            bool: 连接是否成功
        """
        pass

    @abstractmethod
    def fetch_since(self, since: datetime, until: Optional[datetime] = None) -> Iterator['RawItem']:
        """
        获取指定时间范围内的原始数据

        Args:
            since: 开始时间（包含）
            until: 结束时间（包含），None 表示当前时间

        Yields:
            RawItem: 原始数据项
        """
        pass

    @abstractmethod
    def fetch_by_cursor(self, cursor: str, limit: int = 100) -> Iterator['RawItem']:
        """
        基于游标分页获取数据

        Args:
            cursor: 分页游标
            limit: 每页数量

        Yields:
            RawItem: 原始数据项
        """
        pass

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        """
        数据源健康检查

        Returns:
            Dict 包含 status (ok/degraded/down), latency_ms, message
        """
        pass

    def close(self) -> None:
        """关闭连接，子类可覆盖"""
        pass
```

### 1.2 BaseClusterAlgorithm

```python
from abc import ABC, abstractmethod
from typing import List, Tuple
import numpy as np

class BaseClusterAlgorithm(ABC):
    """聚类算法抽象基类"""

    @abstractmethod
    def fit(self, embeddings: np.ndarray) -> 'ClusterResult':
        """
        执行聚类

        Args:
            embeddings: 向量矩阵 (n_samples, n_features)

        Returns:
            ClusterResult: 聚类结果
        """
        pass

    @abstractmethod
    def predict(self, embedding: np.ndarray) -> int:
        """
        预测单个样本所属簇

        Args:
            embedding: 单个向量

        Returns:
            int: 簇标签，-1 表示噪声
        """
        pass
```

### 1.3 BaseLLMProvider

```python
from abc import ABC, abstractmethod
from typing import List, Dict, Any, AsyncIterator

class BaseLLMProvider(ABC):
    """LLM 服务提供者抽象基类"""

    @abstractmethod
    async def summarize(self, texts: List[str], max_length: int = 200) -> str:
        """生成摘要"""
        pass

    @abstractmethod
    async def analyze_sentiment(self, text: str) -> Dict[str, Any]:
        """
        情感分析

        Returns:
            Dict with keys: sentiment (positive/negative/neutral), score (0-1), confidence
        """
        pass

    @abstractmethod
    async def extract_insights(self, context: str, prompt_template: str) -> List[str]:
        """提取关键洞察"""
        pass

    @abstractmethod
    async def stream_generate(self, prompt: str, **kwargs) -> AsyncIterator[str]:
        """流式生成"""
        pass
```

## 2. 核心数据模型 (Pydantic)

### 2.1 RawItem - 原始数据项

```python
from pydantic import BaseModel, Field, HttpUrl
from datetime import datetime
from typing import Optional, List, Dict, Any
from enum import Enum

class ContentType(str, Enum):
    """内容类型枚举"""
    NEWS = "news"
    BLOG = "blog"
    SOCIAL = "social"
    FORUM = "forum"
    VIDEO = "video"
    REPORT = "report"
    OTHER = "other"

class RawItem(BaseModel):
    """
    原始数据项

    从数据源读取的原始格式，包含最完整的信息
    """
    # 唯一标识
    id: Optional[str] = Field(None, description="数据源提供的唯一ID")
    uuid: str = Field(..., description="系统生成的UUID")

    # 内容信息
    title: str = Field(..., min_length=1, max_length=500, description="标题")
    content: str = Field(..., min_length=1, description="正文内容（HTML或纯文本）")
    content_type: ContentType = Field(default=ContentType.OTHER, description="内容类型")

    # 来源信息
    source_name: str = Field(..., description="数据源名称，如 trendradar")
    source_url: HttpUrl = Field(..., description="原始URL")
    source_weight: float = Field(default=1.0, ge=0.0, le=10.0, description="来源权重")

    # 时间信息
    published_at: datetime = Field(..., description="发布时间")
    collected_at: datetime = Field(default_factory=datetime.utcnow, description="采集时间")

    # 元数据
    author: Optional[str] = Field(None, description="作者")
    tags: List[str] = Field(default_factory=list, description="标签列表")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="原始元数据")

    # 媒体资源
    images: List[HttpUrl] = Field(default_factory=list, description="图片URL列表")
    videos: List[HttpUrl] = Field(default_factory=list, description="视频URL列表")

    # 原始数据保留
    raw_data: Optional[Dict[str, Any]] = Field(None, description="原始数据备份")

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }
```

### 2.2 CleanItem - 清洗后的数据项

```python
class CleanItem(BaseModel):
    """
    清洗后的数据项

    经过 Data Processor 处理后的标准化数据
    """
    # 继承 RawItem 的核心字段
    uuid: str
    title: str
    content: str
    content_text: str = Field(..., description="纯文本内容（去HTML）")
    content_type: ContentType

    # 来源信息
    source_name: str
    source_url: str
    source_weight: float

    # 时间信息
    published_at: datetime
    collected_at: datetime
    processed_at: datetime = Field(default_factory=datetime.utcnow)

    # 清洗结果
    quality_score: float = Field(..., ge=0.0, le=1.0, description="质量评分")
    is_duplicate: bool = Field(default=False, description="是否重复")
    duplicate_of: Optional[str] = Field(None, description="重复项的UUID")
    simhash: Optional[str] = Field(None, description="SimHash指纹")

    # 特征提取
    keywords: List[str] = Field(default_factory=list, description="提取的关键词")
    entities: List[Dict[str, Any]] = Field(default_factory=list, description="命名实体")
    word_count: int = Field(..., ge=0, description="字数")

    # 分类标签
    category: Optional[str] = Field(None, description="自动分类")
    tags: List[str]

    # 状态追踪
    status: str = Field(default="pending", description="处理状态: pending/clustered/summarized")

    # 关联原始数据
    raw_item_uuid: str = Field(..., description="关联的 RawItem UUID")
```

### 2.3 Cluster - 聚类结果

```python
class Cluster(BaseModel):
    """
    内容聚类

    相似内容的聚合结果
    """
    # 标识
    id: str = Field(..., description="聚类唯一ID")

    # 时间范围
    start_time: datetime = Field(..., description="聚类最早内容时间")
    end_time: datetime = Field(..., description="聚类最晚内容时间")
    created_at: datetime = Field(default_factory=datetime.utcnow)

    # 成员
    item_uuids: List[str] = Field(..., description="成员 CleanItem UUID 列表")
    item_count: int = Field(..., ge=1, description="成员数量")

    # 聚类特征
    centroid: Optional[List[float]] = Field(None, description="簇中心向量")
    topic_keywords: List[str] = Field(default_factory=list, description="主题关键词")
    representative_title: str = Field(..., description="代表性标题")

    # 统计信息
    source_distribution: Dict[str, int] = Field(
        default_factory=dict,
        description="来源分布 {source_name: count}"
    )
    sentiment_distribution: Dict[str, int] = Field(
        default_factory=dict,
        description="情感分布 {positive: n, negative: n, neutral: n}"
    )

    # 热度计算
    heat_score: float = Field(..., ge=0.0, description="热度评分")
    heat_factors: Dict[str, float] = Field(
        default_factory=dict,
        description="热度因子 {recency: 0.x, volume: 0.x, source_weight: 0.x}"
    )

    # 报告关联
    report_type: Optional[str] = Field(None, description="关联的报告类型")
    is_featured: bool = Field(default=False, description="是否重点报道")

    # LLM 分析结果（关联 Summary）
    summary_id: Optional[str] = Field(None, description="关联的 Summary ID")
```

### 2.4 Summary - LLM 分析摘要

```python
class Summary(BaseModel):
    """
    LLM 分析摘要

    对聚类内容的智能分析结果
    """
    # 标识
    id: str = Field(..., description="摘要唯一ID")
    cluster_id: str = Field(..., description="关联的 Cluster ID")
    created_at: datetime = Field(default_factory=datetime.utcnow)

    # 内容摘要
    short_summary: str = Field(
        ...,
        max_length=200,
        description="一句话摘要（50字以内）"
    )
    detailed_summary: str = Field(
        ...,
        max_length=2000,
        description="详细摘要（500字以内）"
    )
    key_points: List[str] = Field(
        default_factory=list,
        max_length=10,
        description="关键要点列表"
    )

    # 情感分析
    overall_sentiment: str = Field(
        ...,
        pattern="^(positive|negative|neutral|mixed)$",
        description="整体情感倾向"
    )
    sentiment_score: float = Field(..., ge=-1.0, le=1.0, description="情感分数")
    sentiment_confidence: float = Field(..., ge=0.0, le=1.0, description="置信度")

    # 洞察提取
    insights: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="洞察列表，每项包含 type, content, importance"
    )

    # 竞品相关
    mentioned_competitors: List[str] = Field(
        default_factory=list,
        description="提及的竞品名称"
    )
    mentioned_products: List[str] = Field(
        default_factory=list,
        description="提及的产品/游戏名称"
    )

    # 分类标签
    topic_category: Optional[str] = Field(None, description="主题分类")
    urgency_level: str = Field(
        default="normal",
        pattern="^(low|normal|high|urgent)$",
        description="紧急程度"
    )

    # 元数据
    llm_model: str = Field(..., description="使用的LLM模型")
    tokens_used: int = Field(..., ge=0, description="消耗的token数")
    processing_time_ms: int = Field(..., ge=0, description="处理耗时")
```

### 2.5 Report - 报告实体

```python
class ReportType(str, Enum):
    """报告类型枚举"""
    DAILY = "daily"
    WEEKLY = "weekly"
    TOPIC = "topic"

class ReportStatus(str, Enum):
    """报告状态枚举"""
    PENDING = "pending"
    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"

class Report(BaseModel):
    """
    情报报告

    最终生成的报告实体
    """
    # 标识
    id: str = Field(..., description="报告唯一ID")
    report_type: ReportType

    # 时间范围
    start_date: datetime = Field(..., description="报告覆盖开始时间")
    end_date: datetime = Field(..., description="报告覆盖结束时间")
    generated_at: datetime = Field(default_factory=datetime.utcnow)

    # 内容
    title: str = Field(..., description="报告标题")
    subtitle: Optional[str] = Field(None, description="副标题")

    # 统计概览
    statistics: Dict[str, Any] = Field(
        default_factory=dict,
        description="统计信息 {total_items: n, total_clusters: n, sources: [...]}"
    )

    # 报告结构
    sections: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="报告章节结构"
    )
    featured_clusters: List[str] = Field(
        default_factory=list,
        description="重点聚类ID列表"
    )

    # 输出文件
    markdown_path: Optional[str] = Field(None, description="Markdown文件路径")
    html_path: Optional[str] = Field(None, description="HTML文件路径")

    # 状态
    status: ReportStatus = Field(default=ReportStatus.PENDING)
    error_message: Optional[str] = Field(None, description="错误信息")

    # 元数据
    config_snapshot: Dict[str, Any] = Field(
        default_factory=dict,
        description="生成时的配置快照"
    )
```

## 3. 模块间函数签名

### 3.1 Source Reader 模块

```python
# src/readers/trendradar_reader.py
from typing import Iterator, Optional
from datetime import datetime

class TrendRadarReader(BaseSourceReader):
    """TrendRadar 数据源读取器"""

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.api_endpoint = config['api_endpoint']
        self.api_key = config['api_key']

    def connect(self) -> bool:
        """建立API连接"""
        pass

    def fetch_since(
        self,
        since: datetime,
        until: Optional[datetime] = None
    ) -> Iterator[RawItem]:
        """获取时间范围内的数据"""
        pass

    def fetch_by_cursor(
        self,
        cursor: str,
        limit: int = 100
    ) -> Iterator[RawItem]:
        """游标分页获取"""
        pass

    def health_check(self) -> Dict[str, Any]:
        """健康检查"""
        pass

# 工厂函数
def create_reader(source_type: str, config: Dict[str, Any]) -> BaseSourceReader:
    """创建对应类型的读取器"""
    readers = {
        'trendradar': TrendRadarReader,
        'rss': RSSReader,
        'api': GenericAPIReader,
    }
    return readers[source_type](config)
```

### 3.2 Data Processor 模块

```python
# src/processors/cleaner.py
from typing import List, Tuple

class DataCleaner:
    """数据清洗器"""

    def __init__(self, config: Dict[str, Any]):
        self.simhash_threshold = config.get('simhash_threshold', 0.85)
        self.min_quality_score = config.get('min_quality_score', 0.3)
        self.min_content_length = config.get('min_content_length', 100)

    def clean(self, raw_item: RawItem) -> Optional[CleanItem]:
        """
        清洗单个原始数据项

        Returns:
            CleanItem: 清洗成功
            None: 清洗失败（质量不达标）
        """
        pass

    def deduplicate(
        self,
        items: List[CleanItem]
    ) -> Tuple[List[CleanItem], List[CleanItem]]:
        """
        去重处理

        Returns:
            (唯一项列表, 重复项列表)
        """
        pass

    def calculate_quality_score(self, item: RawItem) -> float:
        """计算内容质量评分"""
        pass

# src/processors/feature_extractor.py
class FeatureExtractor:
    """特征提取器"""

    def extract_keywords(self, text: str, top_k: int = 10) -> List[str]:
        """提取关键词"""
        pass

    def extract_entities(self, text: str) -> List[Dict[str, Any]]:
        """提取命名实体"""
        pass

    def compute_embedding(self, text: str) -> List[float]:
        """计算文本向量"""
        pass
```

### 3.3 Cluster Engine 模块

```python
# src/clustering/engine.py
import numpy as np
from typing import List, Dict, Any

class ClusterEngine:
    """聚类引擎"""

    def __init__(self, config: Dict[str, Any]):
        self.algorithm = config.get('algorithm', 'hdbscan')
        self.min_cluster_size = config.get('min_cluster_size', 3)
        self.min_samples = config.get('min_samples', 2)

    def cluster(
        self,
        items: List[CleanItem],
        embeddings: np.ndarray
    ) -> List[Cluster]:
        """
        执行聚类

        Args:
            items: 待聚类的数据项
            embeddings: 对应的向量矩阵

        Returns:
            Cluster 列表
        """
        pass

    def compute_heat_score(
        self,
        cluster: Cluster,
        items: List[CleanItem]
    ) -> float:
        """计算聚类热度"""
        pass

    def extract_topic_keywords(
        self,
        cluster: Cluster,
        items: List[CleanItem]
    ) -> List[str]:
        """提取主题关键词"""
        pass

# src/clustering/algorithms/hdbscan_algo.py
class HDBSCANAlgorithm(BaseClusterAlgorithm):
    """HDBSCAN 聚类实现"""

    def __init__(self, min_cluster_size: int = 3, min_samples: int = 2):
        self.min_cluster_size = min_cluster_size
        self.min_samples = min_samples
        self.model = None

    def fit(self, embeddings: np.ndarray) -> 'ClusterResult':
        """执行聚类"""
        pass

    def predict(self, embedding: np.ndarray) -> int:
        """预测簇标签"""
        pass
```

### 3.4 LLM Analyzer 模块

```python
# src/llm/provider.py
import litellm
from typing import List, Dict, Any, AsyncIterator

class LiteLLMProvider(BaseLLMProvider):
    """基于 litellm 的 LLM 提供者"""

    def __init__(self, config: Dict[str, Any]):
        self.model = config['model']  # e.g., "gpt-4", "claude-3-opus"
        self.api_key = config.get('api_key')
        self.base_url = config.get('base_url')
        self.max_tokens = config.get('max_tokens', 2000)
        self.temperature = config.get('temperature', 0.3)

    async def summarize(
        self,
        texts: List[str],
        max_length: int = 200
    ) -> str:
        """生成摘要"""
        pass

    async def analyze_sentiment(self, text: str) -> Dict[str, Any]:
        """情感分析"""
        pass

    async def extract_insights(
        self,
        context: str,
        prompt_template: str
    ) -> List[str]:
        """提取洞察"""
        pass

    async def stream_generate(
        self,
        prompt: str,
        **kwargs
    ) -> AsyncIterator[str]:
        """流式生成"""
        pass

# src/llm/analyzer.py
class LLMAnalyzer:
    """LLM 分析器"""

    def __init__(self, provider: BaseLLMProvider):
        self.provider = provider

    async def analyze_cluster(
        self,
        cluster: Cluster,
        items: List[CleanItem]
    ) -> Summary:
        """
        分析单个聚类

        Args:
            cluster: 待分析的聚类
            items: 聚类成员详情

        Returns:
            Summary: 分析摘要
        """
        pass

    async def batch_analyze(
        self,
        clusters: List[Cluster],
        items_map: Dict[str, CleanItem],
        max_concurrency: int = 5
    ) -> List[Summary]:
        """批量分析多个聚类"""
        pass
```

### 3.5 Report Builder 模块

```python
# src/reports/builder.py
from typing import List, Dict, Any, Optional
from datetime import datetime

class ReportBuilder:
    """报告构建器"""

    def __init__(self, config: Dict[str, Any]):
        self.template_dir = config['template_dir']
        self.output_dir = config['output_dir']
        self.company_name = config.get('company_name', '游戏公司')

    def build(
        self,
        report_type: ReportType,
        start_date: datetime,
        end_date: datetime,
        clusters: List[Cluster],
        summaries: List[Summary]
    ) -> Report:
        """
        构建报告

        Args:
            report_type: 报告类型
            start_date: 开始时间
            end_date: 结束时间
            clusters: 聚类列表
            summaries: 摘要列表

        Returns:
            Report: 报告实体
        """
        pass

    def render_markdown(
        self,
        report: Report,
        template_name: Optional[str] = None
    ) -> str:
        """渲染 Markdown"""
        pass

    def render_html(
        self,
        report: Report,
        template_name: Optional[str] = None
    ) -> str:
        """渲染 HTML"""
        pass

    def save_report(
        self,
        report: Report,
        formats: List[str] = ['markdown', 'html']
    ) -> Dict[str, str]:
        """保存报告到文件"""
        pass

# src/reports/sections.py
class SectionBuilder:
    """报告章节构建器"""

    def build_overview(
        self,
        clusters: List[Cluster],
        summaries: List[Summary]
    ) -> Dict[str, Any]:
        """构建概览章节"""
        pass

    def build_hot_topics(
        self,
        clusters: List[Cluster],
        summaries: List[Summary],
        top_n: int = 10
    ) -> Dict[str, Any]:
        """构建热点话题章节"""
        pass

    def build_competitor_analysis(
        self,
        summaries: List[Summary]
    ) -> Dict[str, Any]:
        """构建竞品分析章节"""
        pass
```

### 3.6 Storage Manager 模块

```python
# src/storage/manager.py
from typing import List, Optional, Dict, Any
from datetime import datetime

class StorageManager:
    """存储管理器"""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = None

    def init_schema(self) -> None:
        """初始化数据库表结构"""
        pass

    def save_raw_items(self, items: List[RawItem]) -> int:
        """批量保存原始数据，返回保存数量"""
        pass

    def save_clean_items(self, items: List[CleanItem]) -> int:
        """批量保存清洗后数据"""
        pass

    def save_clusters(self, clusters: List[Cluster]) -> int:
        """批量保存聚类结果"""
        pass

    def save_summaries(self, summaries: List[Summary]) -> int:
        """批量保存摘要"""
        pass

    def save_report(self, report: Report) -> str:
        """保存报告"""
        pass

    def get_items_by_timerange(
        self,
        start: datetime,
        end: datetime,
        status: Optional[str] = None
    ) -> List[CleanItem]:
        """按时间范围获取数据项"""
        pass

    def search_items(
        self,
        query: str,
        limit: int = 100
    ) -> List[CleanItem]:
        """FTS5 全文搜索"""
        pass

    def get_clusters_by_report_type(
        self,
        report_type: str,
        start: datetime,
        end: datetime
    ) -> List[Cluster]:
        """获取指定报告类型的聚类"""
        pass
```

### 3.7 Scheduler 模块

```python
# src/scheduler/tasks.py
from datetime import datetime, timedelta
from typing import Callable, Optional

class TaskScheduler:
    """任务调度器"""

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.jobs = []

    def schedule_daily_report(
        self,
        hour: int = 9,
        minute: int = 0,
        callback: Optional[Callable] = None
    ) -> None:
        """调度日报生成任务"""
        pass

    def schedule_weekly_report(
        self,
        day_of_week: int = 1,  # Monday
        hour: int = 9,
        minute: int = 0,
        callback: Optional[Callable] = None
    ) -> None:
        """调度周报生成任务"""
        pass

    def schedule_data_collection(
        self,
        interval_minutes: int = 30,
        callback: Optional[Callable] = None
    ) -> None:
        """调度数据采集任务"""
        pass

    def run_once(
        self,
        task_type: str,
        params: Dict[str, Any]
    ) -> Any:
        """立即执行一次任务"""
        pass

    def start(self) -> None:
        """启动调度器"""
        pass

    def stop(self) -> None:
        """停止调度器"""
        pass
```

## 4. 错误处理

### 4.1 自定义异常

```python
# src/exceptions.py

class IntelligenceReportError(Exception):
    """基础异常"""
    pass

class SourceConnectionError(IntelligenceReportError):
    """数据源连接错误"""
    pass

class DataValidationError(IntelligenceReportError):
    """数据验证错误"""
    pass

class ClusteringError(IntelligenceReportError):
    """聚类错误"""
    pass

class LLMError(IntelligenceReportError):
    """LLM 调用错误"""
    pass

class ReportGenerationError(IntelligenceReportError):
    """报告生成错误"""
    pass
```
