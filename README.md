# 情报周报系统

<p align="center">
  <img src="docs/assets/logo.png" alt="情报周报系统 Logo" width="200">
</p>

<p align="center">
  <strong>游戏行业情报采集、分析与报告生成平台</strong>
</p>

<p align="center">
  <a href="#功能特性">功能特性</a> •
  <a href="#快速开始">快速开始</a> •
  <a href="#安装部署">安装部署</a> •
  <a href="#使用示例">使用示例</a> •
  <a href="#项目结构">项目结构</a>
</p>

---

## 项目简介

情报周报系统是一个专为游戏行业设计的情报收集、分析和报告生成平台。系统能够自动从多个数据源采集信息，通过NLP技术进行内容分析和聚类，最终生成结构化的周报报告。

### 核心能力

- **多源数据采集**: 支持RSS订阅、API接口等多种数据源
- **智能内容处理**: 自动清洗、去重、质量评分
- **主题聚类分析**: 基于关键词和语义相似度的智能聚类
- **LLM智能摘要**: 利用大语言模型生成高质量摘要
- **多格式报告**: 支持Markdown、HTML等格式输出
- **Web Dashboard**: 提供可视化的数据展示和管理界面

## 功能特性

### 数据采集
- [x] RSS订阅源自动采集
- [x] 可配置的数据源管理
- [x] 增量采集和去重
- [x] 采集任务调度

### 数据处理
- [x] HTML内容清洗和提取
- [x] 中文分词和关键词提取
- [x] 内容质量自动评分
- [x] SimHash去重算法

### 聚类分析
- [x] 关键词聚类算法
- [x] KMeans语义聚类
- [x] 热度趋势计算
- [x] 情感倾向分析

### LLM分析
- [x] 多模型支持(OpenAI/Anthropic)
- [x] 结构化JSON输出
- [x] Evidence校验机制
- [x] Token使用统计

### 报告生成
- [x] Markdown格式报告
- [x] HTML格式报告
- [x] 自定义报告模板
- [x] 报告历史管理

### Web界面
- [x] 数据概览Dashboard
- [x] 聚类结果展示
- [x] 报告在线预览
- [x] 实时任务状态

## 快速开始

### 环境要求

- Python 3.10+
- SQLite 3.35+ (支持FTS5)
- 可选: Docker 20.10+

### 安装步骤

1. **克隆仓库**

```bash
git clone https://github.com/example/intel-weekly.git
cd intel-weekly
```

2. **创建虚拟环境**

```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
# 或: venv\Scripts\activate  # Windows
```

3. **安装依赖**

```bash
pip install -r requirements.txt
```

4. **初始化系统**

```bash
python main.py init
```

5. **配置API密钥** (可选，用于LLM分析)

```bash
export OPENAI_API_KEY="your-api-key"
# 或: export ANTHROPIC_API_KEY="your-api-key"
```

## 使用示例

### CLI命令

```bash
# 查看系统状态
python main.py status

# 采集数据
python main.py fetch --since 2024-01-01 --until 2024-01-07

# 查看数据源与健康状态
python main.py fetch sources
python main.py fetch health --source rss

# RSS 试运行（不入库）
python main.py fetch --source rss --since 2024-01-01 --dry-run

# 处理数据
python main.py process --min-quality 0.5

# 聚类分析
python main.py cluster --algorithm kmeans --n-clusters 6

# 生成周报
python main.py generate --type weekly --format both --output ./reports

# 启动Web服务
python main.py serve --host 0.0.0.0 --port 8000
```

### Web界面

启动Web服务后，访问 http://localhost:8000 即可使用Dashboard。

主要功能:
- 数据概览: 查看本周数据量和趋势
- 聚类浏览: 查看自动聚类的主题
- 报告管理: 查看和下载生成的报告
- 实时状态: 监控数据处理进度

### API接口

```bash
# 健康检查
curl http://localhost:8000/api/health

# 获取数据列表
curl http://localhost:8000/api/items

# 获取聚类列表
curl http://localhost:8000/api/clusters

# 获取报告列表
curl http://localhost:8000/api/reports
```

## 安装部署

### Docker部署

1. **构建镜像**

```bash
docker build -t intel-weekly:latest .
```

2. **运行容器**

```bash
docker run -d \
  --name intel-weekly \
  -p 8000:8000 \
  -v $(pwd)/data:/app/data \
  -v $(pwd)/output:/app/output \
  -e OPENAI_API_KEY=$OPENAI_API_KEY \
  intel-weekly:latest
```

### Docker Compose部署

```bash
docker-compose up -d
```

### 生产环境部署

参考 [docs/deployment.md](docs/deployment.md) 获取详细的生产环境部署指南。

## 项目结构

```
intel-weekly/
├── src/                    # 源代码
│   ├── cli/               # 命令行接口
│   ├── clustering/        # 聚类算法
│   ├── llm/               # LLM集成
│   ├── models/            # 数据模型
│   ├── processors/        # 数据处理
│   ├── readers/           # 数据读取
│   ├── reports/           # 报告生成
│   ├── storage/           # 数据存储
│   ├── utils/             # 工具函数
│   └── web/               # Web应用
├── tests/                  # 测试代码
│   ├── unit/              # 单元测试
│   ├── integration/       # 集成测试
│   └── e2e/               # 端到端测试
├── configs/                # 配置文件
├── data/                   # 数据目录
│   ├── db/                # 数据库文件
│   ├── logs/              # 日志文件
│   └── cache/             # 缓存文件
├── output/                 # 输出目录
│   └── reports/           # 生成的报告
├── docs/                   # 文档
├── scripts/                # 脚本工具
├── requirements.txt        # 生产依赖
├── requirements-dev.txt    # 开发依赖
├── pyproject.toml         # 项目配置
├── main.py                # 主入口
└── README.md              # 项目说明
```

## 配置说明

### 主配置文件

配置文件位于 `configs/report_builder.yaml`:

```yaml
app:
  name: intel-weekly
  version: 2.0.0
  timezone: Asia/Shanghai

storage:
  database:
    path: ./data/db/intelligence.db

llm:
  default_model: gpt-4o-mini
  models:
    gpt-4o-mini:
      provider: openai
      model: gpt-4o-mini
      temperature: 0.7

clustering:
  algorithm: keyword
  min_cluster_size: 3

reports:
  output_dir: ./output/reports
  formats:
    - markdown
    - html
```

### RSS 数据源配置（`configs/sources.yaml`）

默认启用 `rss_gaming_news`，已接入并验证 15 个 RSS 源，覆盖五维标签：

- `competitor`: GameSpot, PC Gamer
- `tech`: GameDeveloper, OpenAI News, DeepMind Blog, MIT Technology Review, Android Developers Blog, Apple Developer News
- `policy`: CMA UK News, EU Commission Press
- `market`: GamesIndustry.biz, PocketGamer.biz, MobileGamer.biz
- `sentiment`: Eurogamer, Rock Paper Shotgun

关键采集参数：

- `collection.max_items_per_fetch`: 每个 feed 单次最多采集条数（默认 40）
- `collection.max_total_items_per_run`: RSS 单次总采集上限（默认 300）
- `collection.min_entry_date_fresh_days`: 源新鲜度阈值（默认 30 天，超阈值仅告警不终止）

源治理命令：

```bash
# 源列表（含 healthy/total 摘要）
python main.py fetch sources

# RSS 源逐条健康检查（HTTP / entries / status）
python main.py fetch health --source rss
```

### 源失效替换策略

- 连续出现 `4xx/5xx` 或 `entries=0` 的源，先在 `fetch health --source rss` 中确认。
- 连续失败达到阈值（建议 3 次）后，将该 feed 在 `configs/sources.yaml` 标记为替代源或临时移除。
- 替换后执行 `fetch --source rss --dry-run` 验证，再恢复正常采集。

### 环境变量

| 变量名 | 说明 | 默认值 |
|--------|------|--------|
| `INTEL_WEEKLY_CONFIG` | 配置文件路径 | `configs/report_builder.yaml` |
| `INTEL_WEEKLY_SOURCES_CONFIG` | 数据源配置文件路径 | `configs/sources.yaml` |
| `OPENAI_API_KEY` | OpenAI API密钥 | - |
| `ANTHROPIC_API_KEY` | Anthropic API密钥 | - |
| `ENV` | 运行环境 | `development` |
| `LOG_LEVEL` | 日志级别 | `INFO` |

## 开发指南

### 运行测试

```bash
# 运行所有测试
./scripts/run_tests.sh

# 运行单元测试
./scripts/run_tests.sh unit

# 运行集成测试
./scripts/run_tests.sh integration

# 生成覆盖率报告
./scripts/run_tests.sh coverage
```

### 代码检查

```bash
# 运行所有检查
./scripts/lint.sh

# 自动修复问题
./scripts/lint.sh fix
```

### 项目开发

参考 [CLAUDE.md](CLAUDE.md) 获取架构决策和设计文档。

## 技术栈

- **后端**: Python 3.10+, FastAPI, SQLAlchemy
- **数据处理**: pandas, numpy, scikit-learn, jieba
- **NLP**: sentence-transformers (可选)
- **LLM**: OpenAI API, Anthropic API, LiteLLM
- **数据库**: SQLite with FTS5
- **前端**: HTML/TailwindCSS, Jinja2模板
- **部署**: Docker, Docker Compose

## 贡献指南

1. Fork 本仓库
2. 创建特性分支 (`git checkout -b feature/amazing-feature`)
3. 提交更改 (`git commit -m 'Add amazing feature'`)
4. 推送分支 (`git push origin feature/amazing-feature`)
5. 创建 Pull Request

## 许可证

本项目采用 MIT 许可证 - 详见 [LICENSE](LICENSE) 文件

## 致谢

- [FastAPI](https://fastapi.tiangolo.com/) - 高性能Web框架
- [SQLAlchemy](https://www.sqlalchemy.org/) - ORM工具
- [scikit-learn](https://scikit-learn.org/) - 机器学习库
- [Rich](https://rich.readthedocs.io/) - 终端美化

---

<p align="center">
  Made with ❤️ by Intelligence Team
</p>

---

## 项目集成与测试说明

### 创建的文件清单

本次集成任务创建了以下文件：

#### 1. 依赖和配置
- `/Users/zorro/Desktop/4399/情报调研/requirements.txt` - Python生产依赖
- `/Users/zorro/Desktop/4399/情报调研/requirements-dev.txt` - Python开发依赖
- `/Users/zorro/Desktop/4399/情报调研/pyproject.toml` - 项目配置(包含black/ruff/mypy/pytest配置)

#### 2. 测试基础设施
- `/Users/zorro/Desktop/4399/情报调研/tests/__init__.py` - 测试包初始化
- `/Users/zorro/Desktop/4399/情报调研/tests/conftest.py` - pytest fixtures配置
- `/Users/zorro/Desktop/4399/情报调研/tests/integration/__init__.py` - 集成测试包
- `/Users/zorro/Desktop/4399/情报调研/tests/integration/test_full_pipeline.py` - 完整流水线测试
- `/Users/zorro/Desktop/4399/情报调研/tests/integration/test_api.py` - API集成测试
- `/Users/zorro/Desktop/4399/情报调研/tests/e2e/__init__.py` - E2E测试包
- `/Users/zorro/Desktop/4399/情报调研/tests/e2e/test_cli.py` - CLI端到端测试

#### 3. 脚本和CI
- `/Users/zorro/Desktop/4399/情报调研/scripts/run_tests.sh` - 测试运行脚本
- `/Users/zorro/Desktop/4399/情报调研/scripts/lint.sh` - 代码检查脚本
- `/Users/zorro/Desktop/4399/情报调研/.github/workflows/ci.yml` - GitHub Actions CI配置

#### 4. 文档
- `/Users/zorro/Desktop/4399/情报调研/README.md` - 项目说明文档
- `/Users/zorro/Desktop/4399/情报调研/CLAUDE.md` - 开发上下文文档

### 测试执行说明

#### 运行所有测试
```bash
./scripts/run_tests.sh
```

#### 运行特定类型测试
```bash
./scripts/run_tests.sh unit         # 单元测试
./scripts/run_tests.sh integration  # 集成测试
./scripts/run_tests.sh e2e          # 端到端测试
./scripts/run_tests.sh coverage     # 覆盖率报告
```

#### 代码检查
```bash
./scripts/lint.sh           # 运行所有检查
./scripts/lint.sh fix       # 自动修复问题
./scripts/lint.sh black     # 仅运行black
./scripts/lint.sh ruff      # 仅运行ruff
./scripts/lint.sh mypy      # 仅运行mypy
```

#### 使用pytest直接运行
```bash
# 安装开发依赖
pip install -r requirements-dev.txt

# 运行测试
pytest tests/ -v

# 运行集成测试
pytest tests/integration -v -m integration

# 运行E2E测试
pytest tests/e2e -v -m e2e

# 生成覆盖率报告
pytest tests/ --cov=src --cov-report=html
```

### 集成测试覆盖

#### 完整流水线测试 (test_full_pipeline.py)
- 数据读取 -> 存储 -> 处理 -> 聚类 -> 分析 -> 报告生成
- 数据流完整性验证
- 错误处理测试
- 数据一致性验证

#### API集成测试 (test_api.py)
- 健康检查端点
- Items API (列表、详情、统计)
- Clusters API (列表、详情、热点)
- Summaries API (列表、详情)
- Reports API (列表、详情)
- 搜索API
- Dashboard API
- 响应格式验证

#### CLI端到端测试 (test_cli.py)
- init/status/config 命令
- fetch/process/cluster/generate 命令
- serve 命令
- 错误处理
- 完整工作流

### CI/CD配置

GitHub Actions工作流包含：
1. **代码质量检查** - black, isort, ruff, mypy
2. **安全扫描** - bandit, safety
3. **单元测试** - Python 3.10/3.11/3.12
4. **集成测试** - 依赖单元测试通过后运行
5. **覆盖率报告** - 生成并上传codecov
6. **E2E测试** - PR和main分支运行
7. **构建测试** - 验证打包
8. **Docker构建** - 可选的容器构建测试

### 验证清单

- [x] requirements.txt 按类别分组，锁定版本号
- [x] requirements-dev.txt 包含pytest, black, ruff, mypy
- [x] pyproject.toml 包含项目元数据和工具配置
- [x] tests/conftest.py 提供数据库、临时目录、示例数据fixtures
- [x] 集成测试覆盖完整数据流
- [x] API测试覆盖所有端点200响应
- [x] CLI测试覆盖所有命令
- [x] 脚本可执行 (chmod +x)
- [x] CI配置支持多Python版本
- [x] README.md 包含项目简介、功能、安装、使用说明
- [x] CLAUDE.md 包含架构决策和常见问题
# 新增功能：优化搜索
