# 情报周报系统架构设计

## 1. 系统概述

情报周报系统是一个面向游戏公司的市场与竞品跟踪平台，从 TrendRadar 采集底座读取数据，经过处理、聚类、LLM分析，最终生成日报/周报/专题报告。

## 2. 模块划分

### 2.1 模块职责边界

| 模块 | 职责 | 核心功能 |
|------|------|----------|
| **Source Reader** | 数据接入层 | 从 TrendRadar 底座读取原始数据，统一数据格式 |
| **Data Processor** | 数据清洗层 | 去重、过滤、标准化、质量评分 |
| **Cluster Engine** | 聚类分析层 | 相似内容聚类、热点识别、主题提取 |
| **LLM Analyzer** | 智能分析层 | 内容摘要、情感分析、竞品洞察生成 |
| **Report Builder** | 报告生成层 | 组装报告结构、渲染模板、输出多格式 |
| **Storage Manager** | 数据存储层 | SQLite + FTS5 数据持久化、索引管理 |
| **Scheduler** | 任务调度层 | 定时任务、报告生成触发、状态监控 |

### 2.2 模块间调用关系图

```mermaid
graph TB
    subgraph 外部系统
        TR[TrendRadar 采集底座]
    end

    subgraph 情报周报系统
        SR[Source Reader<br/>数据接入层]
        DP[Data Processor<br/>数据清洗层]
        SM[Storage Manager<br/>数据存储层]
        CE[Cluster Engine<br/>聚类分析层]
        LLM[LLM Analyzer<br/>智能分析层]
        RB[Report Builder<br/>报告生成层]
        SCH[Scheduler<br/>任务调度层]
    end

    subgraph 输出
        MD[Markdown 报告]
        HTML[HTML 报告]
    end

    TR -->|原始数据| SR
    SR -->|RawItem| DP
    DP -->|CleanItem| SM
    SM -->|Query Result| CE
    CE -->|Cluster| LLM
    LLM -->|Summary| SM
    SM -->|Report Data| RB
    RB -->|渲染| MD
    RB -->|渲染| HTML
    SCH -.->|触发| SR
    SCH -.->|触发| RB
```

### 2.3 数据流图

```mermaid
flowchart TD
    A[TrendRadar API] -->|JSON/原始格式| B[Source Reader]
    B -->|RawItem 列表| C{数据验证}
    C -->|验证通过| D[Data Processor]
    C -->|验证失败| E[错误日志]

    D -->|清洗规则| F[去重引擎]
    F -->|SimHash| G[重复检测]
    G -->|唯一内容| H[质量评分]
    H -->|CleanItem| I[Storage Manager]

    I -->|SQLite 写入| J[(raw_items 表)]
    I -->|FTS5 索引| K[(items_fts 虚拟表)]

    L[Scheduler 触发] -->|时间条件| M[聚类任务]
    M -->|读取窗口数据| J
    J -->|CleanItem 列表| N[Cluster Engine]

    N -->|Embedding 计算| O[向量化]
    O -->|相似度聚类| P[DBSCAN/HDBSCAN]
    P -->|Cluster 列表| Q[LLM Analyzer]

    Q -->|批量摘要| R[内容总结]
    Q -->|情感分析| S[情感评分]
    Q -->|洞察提取| T[关键发现]
    R -->|Summary| U[Storage Manager]
    S -->|Sentiment| U
    T -->|Insight| U

    U -->|写入| V[(clusters 表)]
    U -->|写入| W[(summaries 表)]

    X[报告生成触发] -->|读取| V
    X -->|读取| W
    V -->|Cluster + Summary| Y[Report Builder]

    Y -->|模板渲染| Z[Markdown 生成]
    Y -->|模板渲染| AA[HTML 生成]
    Z -->|文件输出| AB[/reports/YYYYMMDD/]
    AA -->|文件输出| AB
```

## 3. 核心流程说明

### 3.1 数据采集流程

1. **Source Reader** 定期调用 TrendRadar API
2. 原始数据转换为统一的 `RawItem` 格式
3. 基础验证（必填字段、URL 格式、时间范围）
4. 通过验证的数据进入 Processor，失败记录错误日志

### 3.2 数据处理流程

1. **去重引擎** 使用 SimHash 计算内容相似度
2. **质量评分** 基于内容长度、来源权重、时效性打分
3. 清洗后的 `CleanItem` 写入 SQLite + FTS5 索引
4. 标记处理状态（pending/clustered/summarized）

### 3.3 聚类分析流程

1. 按时间窗口（日报:24h / 周报:7d / 专题:自定义）读取数据
2. **Embedding 计算** 使用本地轻量模型或 API
3. **聚类算法** 采用 HDBSCAN（自适应簇数量）
4. 生成 `Cluster` 对象，包含中心主题和成员列表

### 3.4 LLM 分析流程

1. 对每个 Cluster 批量调用 LLM 生成摘要
2. 情感分析（正面/负面/中性）
3. 关键洞察提取（竞品动态、市场趋势）
4. 结果存储为 `Summary` 对象

### 3.5 报告生成流程

1. 根据报告类型读取对应时间窗口的 Clusters 和 Summaries
2. 按热度/重要性排序
3. 渲染 Markdown 模板（基础结构）
4. 渲染 HTML 模板（富媒体展示）
5. 输出到指定目录，支持邮件/IM推送

## 4. 扩展性设计

### 4.1 水平扩展点

- **Source Reader**: 支持多源并行采集（TrendRadar、RSS、API）
- **Cluster Engine**: 聚类任务可拆分为子任务分布式执行
- **LLM Analyzer**: 支持多后端负载均衡（OpenAI、Claude、本地模型）

### 4.2 垂直扩展点

- **报告模板**: 支持自定义模板引擎（Jinja2）
- **分析维度**: 可扩展新的分析器（关键词提取、实体识别）
- **输出格式**: 可扩展 PDF、Word 等格式

## 5. 容错与监控

### 5.1 容错机制

- 数据采集失败：指数退避重试，最大 3 次
- LLM 调用失败：降级到备用模型或跳过该批次
- 聚类异常：使用预设的兜底规则（按时间分桶）

### 5.2 监控指标

- 数据采集量（条/小时）
- 聚类质量评分（轮廓系数）
- LLM 调用成功率 / 延迟
- 报告生成耗时
