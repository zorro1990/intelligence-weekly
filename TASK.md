# 情报周报系统 - 开发任务清单

> 本文件供 Ralph Loop 脚本读取，用于跟踪自动化开发进度。
> 每完成一个任务请将 `[ ]` 改为 `[x]`，并 git commit。

---

## v1 阶段（MVP 跑通管线 + HTML 输出）

- [x] #1 架构设计 — 3 个设计文档（architecture.md / interfaces.md / project-structure.md）+ 2 个配置文件（sources.yaml / report_builder.yaml）
- [x] #2 数据库设计 — SQL 初始化脚本（001_init.sql）+ ORM 模型（models.py）+ StorageManager（manager.py）
- [ ] #3 数据读取层 — 实现 BaseSourceReader 抽象类 + TrendRadarReader（读取热榜 news_items + RSS rss_items）+ FeedparserReader 备用方案
- [ ] #4 数据处理和去重 — 三层去重（URL 精确 → rapidfuzz 标题 → simhash 内容）+ 游戏行业五维度分类（关键词规则）
- [ ] #5 聚类模块 v1 — KMeans 聚类（6-8 个主题）+ 主题关键词提取
- [ ] #6 LLM 摘要生成 — litellm 统一接口 + 强制 JSON 输出 + evidence 硬校验（item_id 必须在 items 表中存在）
- [ ] #7 报告渲染 — Jinja2 模板渲染（Markdown + HTML 同时输出）+ 深色主题卡片式 HTML + Chart.js 统计图表
- [ ] #8 CLI 入口 — `build_report.py --type daily/weekly/topic` 统一命令行入口 + README 使用说明
- [ ] #11 集成测试 — 端到端测试（从 TrendRadar 数据到周报输出）+ 验收标准校验

## v2 阶段（提升质量 + Dashboard + Docker）

- [ ] #5.5 聚类升级 — embedding（sentence-transformers）+ HDBSCAN 自动簇数 + 变化点追踪（NEW/UP/DOWN/DELTA）
- [ ] #9 Web Dashboard — FastAPI 后端 + 前端页面 + 全文检索（FTS5）+ 源治理面板
- [ ] #10 Docker 容器化 — Dockerfile + docker-compose.yml（report-builder / ollama / dashboard 三个服务）
