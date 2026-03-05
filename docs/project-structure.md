# 情报周报系统目录结构设计

## 1. 完整目录树

```
/Users/zorro/Desktop/4399/情报调研/
├── README.md                           # 项目说明文档
├── requirements.txt                    # Python 依赖
├── pyproject.toml                      # 现代 Python 项目配置
├── .env.example                        # 环境变量示例
├── .gitignore                          # Git 忽略配置
│
├── configs/                            # 配置文件目录
│   ├── report_builder.yaml            # 主配置文件
│   ├── sources.yaml                   # 数据源配置
│   └── prompts/                       # LLM Prompt 模板
│       ├── summarize.txt
│       ├── sentiment.txt
│       └── insights.txt
│
├── docs/                              # 文档目录
│   ├── architecture.md                # 架构设计文档
│   ├── interfaces.md                  # 接口契约定义
│   ├── project-structure.md           # 本文件
│   ├── api/                           # API 文档
│   └── deployment.md                  # 部署指南
│
├── src/                               # 源代码目录
│   ├── __init__.py
│   ├── main.py                        # 应用入口
│   ├── cli.py                         # 命令行接口
│   │
│   ├── readers/                       # 数据读取模块
│   │   ├── __init__.py
│   │   ├── base.py                    # BaseSourceReader 抽象类
│   │   ├── trendradar.py              # TrendRadar 读取器
│   │   ├── rss.py                     # RSS 读取器
│   │   ├── api.py                     # 通用 API 读取器
│   │   └── factory.py                 # 读取器工厂
│   │
│   ├── processors/                    # 数据处理模块
│   │   ├── __init__.py
│   │   ├── cleaner.py                 # 数据清洗器
│   │   ├── deduplicator.py            # 去重引擎
│   │   ├── quality_scorer.py          # 质量评分
│   │   └── feature_extractor.py       # 特征提取
│   │
│   ├── clustering/                    # 聚类模块
│   │   ├── __init__.py
│   │   ├── engine.py                  # 聚类引擎主类
│   │   ├── algorithms/                # 聚类算法实现
│   │   │   ├── __init__.py
│   │   │   ├── base.py                # BaseClusterAlgorithm
│   │   │   ├── hdbscan.py             # HDBSCAN 实现
│   │   │   └── dbscan.py              # DBSCAN 实现
│   │   ├── embedding.py               # 向量计算
│   │   └── heat_calculator.py         # 热度计算
│   │
│   ├── llm/                           # LLM 分析模块
│   │   ├── __init__.py
│   │   ├── base.py                    # BaseLLMProvider 抽象类
│   │   ├── provider.py                # LiteLLM 实现
│   │   ├── analyzer.py                # 分析器主类
│   │   ├── prompts.py                 # Prompt 管理
│   │   └── cache.py                   # 响应缓存
│   │
│   ├── reports/                       # 报告生成模块
│   │   ├── __init__.py
│   │   ├── builder.py                 # 报告构建器
│   │   ├── sections.py                # 章节构建器
│   │   ├── templates/                 # 报告模板
│   │   │   ├── markdown/
│   │   │   │   ├── daily.md.j2
│   │   │   │   ├── weekly.md.j2
│   │   │   │   └── topic.md.j2
│   │   │   └── html/
│   │   │       ├── base.html.j2
│   │   │       ├── daily.html.j2
│   │   │       └── weekly.html.j2
│   │   ├── renderers/                 # 渲染器
│   │   │   ├── __init__.py
│   │   │   ├── markdown.py
│   │   │   └── html.py
│   │   └── assets/                    # 静态资源
│   │       ├── css/
│   │       ├── js/
│   │       └── images/
│   │
│   ├── storage/                       # 存储模块
│   │   ├── __init__.py
│   │   ├── manager.py                 # StorageManager
│   │   ├── models.py                  # SQLAlchemy/Peewee 模型
│   │   ├── migrations/                # 数据库迁移
│   │   │   └── 001_init.sql
│   │   └── fts.py                     # FTS5 全文搜索封装
│   │
│   ├── scheduler/                     # 调度模块
│   │   ├── __init__.py
│   │   ├── tasks.py                   # 任务定义
│   │   ├── triggers.py                # 触发器
│   │   └── monitors.py                # 监控
│   │
│   ├── models/                        # 数据模型（Pydantic）
│   │   ├── __init__.py
│   │   ├── raw_item.py                # RawItem
│   │   ├── clean_item.py              # CleanItem
│   │   ├── cluster.py                 # Cluster
│   │   ├── summary.py                 # Summary
│   │   └── report.py                  # Report
│   │
│   ├── config/                        # 配置管理
│   │   ├── __init__.py
│   │   ├── loader.py                  # 配置加载器
│   │   └── validator.py               # 配置验证
│   │
│   ├── utils/                         # 工具函数
│   │   ├── __init__.py
│   │   ├── datetime.py                # 时间处理
│   │   ├── text.py                    # 文本处理
│   │   ├── hash.py                    # 哈希计算（SimHash）
│   │   └── logger.py                  # 日志配置
│   │
│   └── exceptions.py                  # 自定义异常
│
├── tests/                             # 测试目录
│   ├── __init__.py
│   ├── conftest.py                    # pytest 配置
│   ├── unit/                          # 单元测试
│   │   ├── test_readers.py
│   │   ├── test_processors.py
│   │   ├── test_clustering.py
│   │   ├── test_llm.py
│   │   └── test_reports.py
│   ├── integration/                   # 集成测试
│   │   ├── test_pipeline.py
│   │   └── test_end_to_end.py
│   └── fixtures/                      # 测试数据
│       ├── raw_items.json
│       └── sample_report.md
│
├── data/                              # 数据目录（生产环境可挂载卷）
│   ├── db/                            # SQLite 数据库
│   │   └── intelligence.db
│   ├── cache/                         # 缓存数据
│   │   ├── embeddings/
│   │   └── llm_responses/
│   └── logs/                          # 日志文件
│       └── app.log
│
└── output/                            # 输出目录
    └── reports/                       # 生成的报告
        ├── 2024/
        │   ├── 03/
        │   │   ├── 2024-03-01_daily.md
        │   │   ├── 2024-03-01_daily.html
        │   │   ├── 2024-03-04_weekly.md
        │   │   └── 2024-03-04_weekly.html
        │   └── 04/
        └── latest/                    # 最新报告软链接
            ├── daily.md -> ../2024/03/2024-03-01_daily.md
            └── weekly.md -> ../2024/03/2024-03-04_weekly.md
```

## 2. 目录用途说明

### 2.1 根目录

| 文件/目录 | 用途 |
|-----------|------|
| `README.md` | 项目介绍、快速开始指南 |
| `requirements.txt` | Python 依赖列表 |
| `pyproject.toml` | 现代 Python 项目配置（PEP 518/621） |
| `.env.example` | 环境变量模板，包含所有可配置项 |
| `.gitignore` | Git 忽略规则（数据文件、缓存、日志等） |

### 2.2 configs/ - 配置文件

| 文件 | 用途 |
|------|------|
| `report_builder.yaml` | 主配置文件，包含 LLM、聚类、报告参数 |
| `sources.yaml` | 数据源配置，支持多源配置 |
| `prompts/` | LLM Prompt 模板文件，便于热更新 |

### 2.3 docs/ - 文档

| 文件 | 用途 |
|------|------|
| `architecture.md` | 系统架构设计文档 |
| `interfaces.md` | 模块间接口契约定义 |
| `project-structure.md` | 目录结构说明（本文件） |
| `api/` | API 接口文档（如需要对外提供 API） |
| `deployment.md` | 部署和运维指南 |

### 2.4 src/ - 源代码

#### readers/ - 数据读取模块
- 负责从各种数据源采集原始数据
- 实现统一的 `BaseSourceReader` 接口
- 支持 TrendRadar、RSS、通用 API 等多种源

#### processors/ - 数据处理模块
- 数据清洗、去重、质量评分
- 特征提取（关键词、实体、向量）
- 输出标准化的 `CleanItem`

#### clustering/ - 聚类模块
- 内容相似度计算和聚类
- 支持 HDBSCAN、DBSCAN 等算法
- 热度计算和主题提取

#### llm/ - LLM 分析模块
- 基于 litellm 的多后端 LLM 接入
- 摘要生成、情感分析、洞察提取
- Prompt 管理和响应缓存

#### reports/ - 报告生成模块
- 报告结构组装和模板渲染
- 支持 Markdown 和 HTML 双格式输出
- 可扩展的模板系统

#### storage/ - 存储模块
- SQLite + FTS5 数据持久化
- 数据库迁移管理
- 全文搜索封装

#### scheduler/ - 调度模块
- 定时任务管理
- 报告生成触发
- 任务状态监控

#### models/ - 数据模型
- Pydantic 模型定义
- 数据验证和序列化
- 类型提示支持

#### config/ - 配置管理
- YAML 配置加载
- 配置验证和默认值
- 环境变量覆盖

#### utils/ - 工具函数
- 通用工具函数
- 日志、时间、文本处理
- SimHash 等算法实现

### 2.5 tests/ - 测试

| 目录 | 用途 |
|------|------|
| `unit/` | 单元测试，覆盖各模块核心功能 |
| `integration/` | 集成测试，验证模块间协作 |
| `fixtures/` | 测试数据和样本文件 |

### 2.6 data/ - 数据目录

| 子目录 | 用途 |
|--------|------|
| `db/` | SQLite 数据库文件 |
| `cache/` | 向量缓存、LLM 响应缓存 |
| `logs/` | 应用日志文件 |

**注意**: 此目录在生产环境应挂载为持久化卷，不纳入版本控制。

### 2.7 output/ - 输出目录

| 子目录 | 用途 |
|--------|------|
| `reports/YYYY/MM/` | 按年月组织的报告文件 |
| `latest/` | 最新报告的软链接，便于访问 |

## 3. 关键文件说明

### 3.1 入口文件

| 文件路径 | 说明 |
|----------|------|
| `src/main.py` | 应用主入口，初始化各模块并启动服务 |
| `src/cli.py` | 命令行接口，支持手动触发任务和查看状态 |

### 3.2 核心抽象类

| 文件路径 | 说明 |
|----------|------|
| `src/readers/base.py` | `BaseSourceReader` 抽象基类 |
| `src/clustering/algorithms/base.py` | `BaseClusterAlgorithm` 抽象基类 |
| `src/llm/base.py` | `BaseLLMProvider` 抽象基类 |

### 3.3 数据模型

| 文件路径 | 说明 |
|----------|------|
| `src/models/raw_item.py` | `RawItem` Pydantic 模型 |
| `src/models/clean_item.py` | `CleanItem` Pydantic 模型 |
| `src/models/cluster.py` | `Cluster` Pydantic 模型 |
| `src/models/summary.py` | `Summary` Pydantic 模型 |
| `src/models/report.py` | `Report` Pydantic 模型 |

### 3.4 配置文件

| 文件路径 | 说明 |
|----------|------|
| `configs/report_builder.yaml` | 主配置：LLM、聚类、报告参数 |
| `configs/sources.yaml` | 数据源配置：TrendRadar 连接信息等 |

## 4. 模块依赖关系

```
main.py
├── cli.py
├── config/
│   └── loader.py
├── readers/
│   ├── base.py
│   ├── factory.py
│   └── trendradar.py
├── processors/
│   ├── cleaner.py
│   └── feature_extractor.py
├── clustering/
│   ├── engine.py
│   └── algorithms/
├── llm/
│   ├── base.py
│   ├── provider.py
│   └── analyzer.py
├── reports/
│   ├── builder.py
│   ├── sections.py
│   └── renderers/
├── storage/
│   ├── manager.py
│   └── models.py
├── scheduler/
│   └── tasks.py
└── models/
    └── (all pydantic models)
```

## 5. 命名规范

### 5.1 文件命名
- Python 模块：小写 + 下划线（`snake_case.py`）
- 配置文件：小写 + 下划线（`report_builder.yaml`）
- 模板文件：小写 + 点分隔（`daily.md.j2`）
- 测试文件：`test_` 前缀（`test_readers.py`）

### 5.2 类命名
- 抽象基类：`Base` 前缀（`BaseSourceReader`）
- 实现类：具体名称（`TrendRadarReader`）
- Pydantic 模型：名词（`RawItem`、`Cluster`）

### 5.3 函数命名
- 动词 + 名词（`fetch_since`、`calculate_score`）
- 私有函数：`_` 前缀（`_validate_config`）
