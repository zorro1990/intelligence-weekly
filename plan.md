# 情报周报系统 MVP 技术方案（本地开源栈，TrendRadar 作为采集底座）

> **项目背景**：为游戏公司搭建**市场与竞品跟踪系统**，使用 AI 工具收集信息，高效输出报告（日报/周报/专题），给出结论与建议。

---

## 0. 目标与非目标

### 目标（两周内面试可展示）

* 本地持续运行，**自动生成日报/周报/专题 Markdown**（可长期连续产出）
* 报告内容不是信息堆砌，而是结构化：**主题聚类 → 变化点 → 影响（面向游戏业务）→ 建议动作 → 证据链**
* 可追溯：报告每条结论都有对应的原始条目链接/原文摘录
* **行业深度**：产出面向游戏行业的五大维度分析（竞品动态/技术趋势/政策法规/市场数据/玩家舆情）

### 非目标（先不做）

* 不做公司内部协同系统集成（Jira/飞书/企微审批等）
* 不做重反爬与全网爬虫（优先 RSS/稳定源）
* 不强求 UI（先命令行 + Markdown；v2 加 HTML 渲染用于面试展示）

---

## 1. 总体架构（模块边界清晰，便于 Codex 落地）

**TrendRadar（采集/聚合/推送底座）**
→ **report_builder（你的差异化层）**
→ `notes/reports/` 下按类型输出（日报/周报/专题）
→ `data/intel.db`（本地可检索、可追溯的单一数据源）

### 模块职责

1. **TrendRadar**

   * 定时抓取信息源（RSS/平台源）
   * 产出"条目列表"（标题、链接、来源、时间、摘要/正文若可得）
   * （可选）做初步 AI 摘要，但不作为最终报告依据

2. **report_builder（你要让 Codex 实现）**

   * 读取 TrendRadar 的落盘数据（通过 `BaseSourceReader` 接口抽象）
   * 清洗正文/标准化字段
   * 三层去重（URL精确 → 标题模糊 → 内容指纹）
   * 主题聚类（将条目压成 5–8 个主题）
   * 游戏行业维度标注（竞品/技术/政策/市场/舆情）
   * 主题摘要（变化点、影响、建议动作）
   * 渲染报告模板（Markdown + 可选 HTML）
   * 将处理结果写入 `intel.db`，形成可追溯证据链

3. **reader 接口抽象（底座可替换）**

   ```python
   class BaseSourceReader(ABC):
       """读取采集底座的数据，返回标准化的 ItemList"""
       @abstractmethod
       def fetch_items(self, since: datetime, until: datetime) -> list[RawItem]: ...

   class TrendRadarReader(BaseSourceReader):
       """读取 TrendRadar 落盘的 JSON/SQLite 数据"""
       ...

   class FeedparserReader(BaseSourceReader):
       """备用方案：feedparser + trafilatura 直接采集"""
       ...
   ```

---

## 2. 三种报告类型定义

### 2.1 日报（Daily Brief）

* **触发**：`python scripts/build_report.py --type daily --date 2026-03-04`
* **内容**：轻量级，不做聚类
  * 当日新增条目列表（按行业维度分类）
  * 重点标记：含"竞品"或"政策"标签的条目高亮
  * 简要统计面板（今日条数 / 各维度分布 / 新源异常提醒）
* **适用场景**：每日快速浏览，5 分钟了解行业动态

### 2.2 周报（Weekly Intelligence Report）

* **触发**：`python scripts/build_report.py --type weekly --week 2026-W10`
* **内容**：深度分析（本方案的核心产物）
  * 主题聚类 + 变化点追踪 + LLM 结构化摘要
  * 详见第 8 节"周报模板"
* **适用场景**：管理层决策参考，10-15 分钟阅读

### 2.3 专题报告（Topic Deep Dive）

* **触发**：`python scripts/build_report.py --type topic --topic "AI Agent 在游戏中的应用" --days 30`
* **内容**：按指定关键词/主题从历史数据中过滤、深度聚合
  * 时间线梳理（该主题在过去 N 天的演变）
  * 关键事件节点标注
  * 竞品在该主题上的动作对比
  * LLM 生成趋势判断与建议
* **适用场景**：针对特定议题（如"版号政策变化"、"某竞品新品上线"）的深度分析

---

## 3. 游戏行业分析框架（领域化设计，核心差异点）

> 这是区分"通用信息聚合工具"和"游戏行业情报系统"的关键。

### 五大分析维度

| 维度 | 代码标签 | 关注内容 | 典型信号 |
|------|----------|----------|----------|
| 竞品动态 | `competitor` | 新品上线/版本更新/运营活动/财报 | "XX游戏上线"、"版本更新"、"流水破亿" |
| 技术趋势 | `tech` | 引擎/工具/AI在游戏中的应用/新平台 | "Unreal 6"、"AI NPC"、"云游戏" |
| 政策法规 | `policy` | 版号/未成年人保护/出海合规/数据安全 | "版号发放"、"防沉迷"、"GDPR" |
| 市场数据 | `market` | 榜单/下载/收入/融资/并购 | "畅销榜"、"MAU"、"融资" |
| 玩家舆情 | `sentiment` | 社区反馈/口碑/热搜/舆论风险 | "差评"、"退款"、"停服" |

### Prompt 中的行业框架注入

在 `prompts/` 目录下为每种维度配置分析提示词模板，确保 LLM 输出的 `why_it_matters` 和 `actions` 始终对准游戏业务：

```
configs/prompts/
  weekly_topic_prompt.txt       # 周报主题摘要提示词
  daily_brief_prompt.txt        # 日报分类提示词
  topic_deep_dive_prompt.txt    # 专题报告提示词
  game_industry_context.txt     # 游戏行业通用上下文（注入所有 prompt）
```

`game_industry_context.txt` 示例内容：
```
你是一个游戏行业市场情报分析师。你的读者是游戏公司的管理层和产品团队。
分析时请始终从以下角度切入：
1. 对我司产品竞争力的影响
2. 对行业格局的影响（头部/腰部/出海）
3. 需要我司采取的具体应对动作（产品调整/市场策略/合规准备）
4. 时间窗口和紧迫程度
```

### summaries 表增加维度字段

```sql
ALTER TABLE summaries ADD COLUMN category TEXT;  -- competitor/tech/policy/market/sentiment
```

---

## 4. 信息源策略与初始源清单

### 原则

* MVP 阶段**只用纯 RSS feed 和公开 API**，确保采集稳定、不被反爬阻塞
* 不碰微信公众号、需登录的平台、需定制爬虫的政府网站
* **14 个源**起步：7 个 AI/技术 + 7 个游戏行业

### 初始源清单（均为 RSS/API，MVP 可直接接入）

#### AI / 技术（7 个）

| # | 源名称 | 类型 | Feed 地址 | 更新频率 |
|---|--------|------|-----------|----------|
| 1 | Import AI Newsletter | RSS | importai.net | 周更 |
| 2 | The Batch (Andrew Ng) | RSS | deeplearning.ai/the-batch/feed | 周更 |
| 3 | MIT Technology Review | RSS | technologyreview.com/feed | 日更 |
| 4 | arXiv cs.AI | RSS | arxiv.org/rss/cs.AI | 日更 |
| 5 | Hacker News (AI 过滤) | API | HN Algolia API，关键词过滤 | 实时 |
| 6 | OpenAI Blog | RSS | openai.com/blog/rss.xml | 不定期 |
| 7 | Google DeepMind Blog | RSS | deepmind.google/blog/rss.xml | 不定期 |

#### 游戏行业（7 个）

| # | 源名称 | 类型 | Feed 地址 | 关注维度 | 更新频率 |
|---|--------|------|-----------|----------|----------|
| 1 | GamesIndustry.biz | RSS | gamesindustry.biz/feed | 市场/并购 | 日更 |
| 2 | Gamasutra / Game Developer | RSS | gamedeveloper.com/rss.xml | 技术/行业 | 日更 |
| 3 | 白鲸出海 | RSS | baijingapp.com/feed | 出海/市场 | 日更 |
| 4 | Sensor Tower Blog | RSS | sensortower.com/blog/feed | 市场数据 | 周更 |
| 5 | TouchArcade | RSS | toucharcade.com/feed | 手游/竞品 | 日更 |
| 6 | Pocket Gamer | RSS | pocketgamer.com/rss | 手游/市场 | 日更 |
| 7 | GameAnalytics Blog | RSS | gameanalytics.com/blog/feed | 数据/技术 | 周更 |

### 暂不接入的源（记录备查）

以下源内容质量高但 MVP 不做，原因标注如下：

| 源 | 原因 | 未来方案 |
|---|------|----------|
| 机器之心 / 量子位 / AI 前线 | 主要内容在微信公众号，无稳定 RSS | RSSHub 桥接（见下文） |
| 手游那点事 / 游戏葡萄 | 微信公众号为主 | RSSHub 桥接 |
| GameLook / 触乐 | 网站 RSS 不稳定，需验证 | 验证后可加入，或 RSSHub |
| data.ai (App Annie) | 需登录，数据在付费墙后 | 手动导入关键数据 |
| 游戏工委 / 新闻出版署 | 政府网站，无 RSS，需爬虫 | 定制爬虫或 RSSHub |
| 竞品官方公告 | 各家格式不同，需定制爬虫 | 定制爬虫 |

### 未来扩展：RSSHub 桥接方案（当前不做）

> **说明**：此方案记录在此供后续参考，MVP 阶段不实施。

[RSSHub](https://docs.rsshub.app/) 是一个开源的 RSS 生成器，支持将大量无 RSS 的网站/平台转为标准 RSS feed，包括：

* **微信公众号**（通过 WeRSS / feeddd 等第三方服务桥接）
* **国内游戏媒体**（触乐、GameLook 等）
* **政府网站**（新闻出版署公告等）

接入方式：自建 RSSHub 实例 → 配置路由 → 输出标准 RSS → TrendRadar/feedparser 统一读取。这样上层 `report_builder` 完全不需要改动，只需在 `sources.yaml` 中加入新的 RSS URL。

**预计工作量**：1-2 天（部署 RSSHub + 配置 10 个路由）
**前置条件**：MVP v1 跑通后再考虑

### 源治理（MVP 也要做，面试加分）

为每个 source 记录：

* 更新频率、重复率（`dup_rate`）、被报告引用率（`hit_rate`）
* 连续 3 周 `hit_rate = 0` 的源自动标黄，每月人工复核淘汰/替换

---

## 5. 数据存储与目录结构（本地可控、可展示）

### 目录结构（固定）

```
intel/
  configs/
    sources.yaml                # TrendRadar 源配置（或其引用）
    report_builder.yaml         # 聚类数/阈值/报告模板参数
    prompts/
      weekly_topic_prompt.txt   # 周报主题摘要提示词
      daily_brief_prompt.txt    # 日报分类提示词
      topic_deep_dive_prompt.txt # 专题报告提示词
      game_industry_context.txt # 游戏行业通用上下文
  data/
    intel.db                    # SQLite + FTS5
    snapshots/
      2026-03/
        <item_id>.json          # 原始条目快照（可选但推荐）
  notes/
    reports/
      daily/
        2026-03-04.md           # 日报（Markdown）
        2026-03-04.html         # 日报（HTML，浏览器可直接打开）
      weekly/
        2026-W10.md             # 周报（Markdown）
        2026-W10.html           # 周报（HTML）
      topics/
        ai-agent-gaming.md      # 专题报告
        ai-agent-gaming.html    # 专题报告（HTML）
  templates/
    base.html                   # HTML 基础模板（深色主题）
    weekly.html                 # 周报 HTML 模板
    daily.html                  # 日报 HTML 模板
    topic.html                  # 专题 HTML 模板
    static/
      style.css                 # 报告样式（卡片/标签/面板）
      charts.js                 # 简易图表（Chart.js 内联）
  dashboard/                    # Web Dashboard（v2）
    app.py                      # FastAPI 入口
    static/                     # 前端资源
    templates/                  # Dashboard 页面模板
  scripts/
    build_report.py             # 统一报告生成入口（Codex实现）
    backfill.py                 # 回填历史（可选）
  README.md                     # 使用说明 + 演示命令
```

### 报告阅读方式

* **浏览器打开 HTML**（推荐）：直接双击 `.html` 文件，带样式、带图表
* **Obsidian**：把 `notes/` 目录当 vault，阅读 `.md` 文件
* **Web Dashboard**（v2）：`python dashboard/app.py` 启动后访问 `http://localhost:8080`

---

## 6. 数据库设计（最小但够用）

推荐 **SQLite + FTS5**（后续可检索"上周提到的某个趋势"）。

### 表：items（原始条目）

| 字段 | 类型 | 说明 |
|------|------|------|
| `item_id` | TEXT PK | hash(url) |
| `url` | TEXT UNIQUE | 原始链接（去重第一层） |
| `title` | TEXT | 标题 |
| `source` | TEXT | 来源名称 |
| `published_at` | DATETIME | 发布时间 |
| `fetched_at` | DATETIME | 抓取时间 |
| `content_text` | TEXT | 正文（若无则存摘要） |
| `content_hash` | TEXT | simhash 指纹 |
| `lang` | TEXT | 语言 |
| `category` | TEXT | 行业维度标签（competitor/tech/policy/market/sentiment） |
| `raw_snapshot_path` | TEXT | 快照路径（可选） |
| `status` | TEXT | ok/error/dup |

### 表：clusters（主题/聚类）

| 字段 | 类型 | 说明 |
|------|------|------|
| `cluster_id` | TEXT PK | 自动生成 |
| `week` | TEXT | 如 2026-W10 |
| `topic_label` | TEXT | LLM 生成的主题名 |
| `category` | TEXT | 主导行业维度 |
| `keywords` | JSON | 关键词数组 |
| `item_ids` | JSON | 包含的条目 ID 数组 |
| `trend_signal` | TEXT | NEW/UP/DOWN/DELTA（变化点标记） |
| `created_at` | DATETIME | 创建时间 |

### 表：summaries（主题摘要，用于报告）

| 字段 | 类型 | 说明 |
|------|------|------|
| `cluster_id` | TEXT FK | 关联聚类 |
| `week` | TEXT | 周标识 |
| `category` | TEXT | 行业维度 |
| `what_changed` | JSON | 变化点 bullets |
| `why_it_matters` | JSON | 影响 bullets（面向游戏业务） |
| `actions` | JSON | 建议动作 bullets |
| `risks_and_validation` | JSON | 风险与验证 bullets |
| `evidence` | JSON | item_id → quote/snippet 映射 |
| `llm_model` | TEXT | 生成用模型名 |
| `prompt_version` | TEXT | 使用的 prompt 版本标识 |
| `created_at` | DATETIME | 创建时间 |

### 表：reports（报告产物）

| 字段 | 类型 | 说明 |
|------|------|------|
| `report_id` | TEXT PK | 自动生成 |
| `report_type` | TEXT | daily/weekly/topic |
| `period` | TEXT | 日期/周/主题标识 |
| `report_path` | TEXT | 文件路径 |
| `stats_json` | JSON | 条数/去重数/主题数/来源 top 等 |
| `created_at` | DATETIME | 创建时间 |

---

## 7. 去重与聚类策略（MVP v1/v2 分层）

### 三层去重（v1 即实现）

```
第1层：URL 精确匹配 → 直接跳过（最快，过滤完全相同的转载）
第2层：标题模糊匹配 → rapidfuzz, 阈值 90（处理标题微调的转载）
第3层：内容指纹 → simhash, 距离阈值 ≤3（处理换标题的洗稿）
```

被判定为重复的条目 `status` 设为 `dup`，保留但不参与聚类。

### MVP v1 聚类（3–5 天）

* 方式A：按关键词/来源规则分组（最快）
* 方式B：embedding + KMeans（聚 6–8 类）

> v1 的核心是：周报能稳定产出、结构化输出固定。

### MVP v2 聚类（再 1 周）

* embedding：`sentence-transformers`（本地小模型即可，推荐 `all-MiniLM-L6-v2`）
* 聚类：**HDBSCAN**（自动簇数更贴合情报流）
* 主题命名：对每簇抽关键词 + LLM 生成一句话 topic label

---

## 8. "变化点追踪"定义（让周报像真的在服务决策）

**变化点**不是摘要，而是"相对上周的变化"：

* 新出现的主题（`NEW`）
* 明显升温主题（`UP`）
* 明显降温主题（`DOWN`）
* 主题内关键事件/政策/产品更新（`DELTA`）

实现（v2）：

* 取本周 cluster keywords 与上周做相似度匹配
* 相似度低 → `NEW`
* 本周条目数/权重显著上升 → `UP`
* 显著下降 → `DOWN`

---

## 9. LLM 使用规范（本地优先，可替换）

### 目标

* LLM 只做"主题摘要 + 建议动作 + topic label + 行业维度分类"
* 所有结论必须引用 evidence（item 链接/摘录）
* evidence 中引用的 `item_id` 必须在 items 表中存在（**硬校验，防幻觉**）

### 接入方式（litellm 统一接口，一行配置切换）

通过 [litellm](https://github.com/BerriAI/litellm) 统一调用接口，支持所有主流 LLM 后端，**代码不需要改，只改配置文件**：

```python
import litellm
response = litellm.completion(
    model=config["llm"]["model"],
    messages=[...],
    response_format={"type": "json_object"}
)
```

#### 支持的 LLM 后端配置清单（2026.3 最新）

```yaml
# report_builder.yaml → llm 配置段
# 取消注释你要用的那一行即可

llm:
  ## ─── 本地模型（免费，数据不出域，通过 Ollama 运行）───
  model: ollama/qwen3.5:9b               # 阿里 Qwen3.5 本地版，中文最强开源
  # model: ollama/deepseek-v3.2:8b        # DeepSeek V3.2 本地版
  # model: ollama/glm-4.7:9b              # 智谱 GLM-4.7，开源第一
  # model: ollama/llama4:8b               # Meta Llama 4 本地版
  # model: ollama/gemma3:9b               # Google Gemma 3 本地版

  ## ─── 国外 API（质量高）───
  # model: gpt-5                          # OpenAI GPT-5，开发者/Agent 专用
  # model: gpt-5.3-instant                # OpenAI GPT-5.3 Instant，轻量对话
  # model: o4-mini                        # OpenAI o4-mini，推理模型（性价比）
  # model: claude-opus-4.6                # Anthropic Claude Opus 4.6，最强综合
  # model: claude-sonnet-4.6              # Anthropic Claude Sonnet 4.6，均衡
  # model: gemini/gemini-3.1-pro          # Google Gemini 3.1 Pro，多模态推理
  # model: gemini/gemini-3.1-flash-lite   # Google Gemini 3.1 Flash-Lite，最快最便宜

  ## ─── 国内 API（无需科学上网，中文优化）───
  # model: deepseek/deepseek-v3.2         # DeepSeek V3.2，开源旗舰
  # model: deepseek/deepseek-r2           # DeepSeek R2，高级推理
  # model: dashscope/qwen3-max            # 阿里 Qwen3-Max，自带工具调用
  # model: dashscope/qwen3.5-plus         # 阿里 Qwen3.5-Plus，开源媲美 Gemini 3 Pro
  # model: zhipu/glm-5                    # 智谱 GLM-5，系统工程 + 长程 Agent
  # model: zhipu/glm-4.7-flash            # 智谱 GLM-4.7-Flash（免费额度）
  # model: moonshot/kimi-k2.5             # 月之暗面 Kimi K2.5，Agent 集群架构
  # model: doubao/doubao-2.0-pro          # 字节豆包 2.0 Pro

  ## ─── API Key 配置（环境变量，不写死在配置文件）───
  # api_key: ${OPENAI_API_KEY}
  # api_key: ${ANTHROPIC_API_KEY}
  # api_key: ${DEEPSEEK_API_KEY}
  # api_key: ${DASHSCOPE_API_KEY}
  # api_key: ${ZHIPUAI_API_KEY}
  # api_key: ${MOONSHOT_API_KEY}
  # api_key: ${DOUBAO_API_KEY}
  # api_key: ${GEMINI_API_KEY}
```

> **API Key 安全**：所有 key 通过环境变量注入（`export DEEPSEEK_API_KEY=sk-xxx`），不写死在配置文件或代码中。

#### 推荐策略

| 场景 | 推荐模型 | 原因 |
|------|----------|------|
| **开发调试** | DeepSeek V3.2 API | 便宜、中文好、速度快、开源旗舰 |
| **面试演示** | 本地 Ollama (`qwen3.5:9b`) | 展示"数据不出域"能力，零成本 |
| **生产使用** | 按公司政策选择 | 国内用 Qwen3-Max / DeepSeek，国外用 GPT-5 |
| **最高质量** | Claude Opus 4.6 或 Gemini 3.1 Pro | 周报质量最好，但成本高 |

### 性能估算

* 假设每周 ~200 条 × 平均 500 字 ≈ 10 万字输入
* 聚成 6-8 个 cluster，每个 cluster 一次 LLM 调用（~8 次）

| 后端 | 单次调用耗时 | 总耗时 | 单周成本 |
|------|-------------|--------|----------|
| 本地 Ollama 7B | 30-60 秒 | ~8 分钟 | ¥0 |
| DeepSeek API | 3-5 秒 | ~30 秒 | ~¥0.1 |
| GPT-4o-mini | 3-5 秒 | ~30 秒 | ~¥0.5 |
| GPT-4o | 5-10 秒 | ~1 分钟 | ~¥5 |

### 输出格式（强制 JSON，便于模板渲染）

每个 cluster 生成一个 JSON：

```json
{
  "topic_label": "...",
  "category": "competitor|tech|policy|market|sentiment",
  "what_changed": ["...", "..."],
  "why_it_matters": ["...(面向游戏业务)...", "..."],
  "actions": ["...", "..."],
  "risks_and_validation": ["...", "..."],
  "evidence": [
    {"item_id": "...", "url": "...", "title": "...", "quote": "..."}
  ]
}
```

---

## 10. 报告模板（Markdown 结构固定）

### 10.1 周报模板

1. **本周概览（面板）**

   * 抓取条目数、去重后条目数、有效条目数
   * 主题数
   * 各行业维度分布（竞品 X 条 / 技术 X 条 / 政策 X 条...）
   * Top 来源
   * Top 关键词/热词变化（v2）

2. **Top 主题 1..N（5–8 个）**
   每个主题固定五段：

   * 🏷️ 维度标签（竞品/技术/政策/市场/舆情）+ 变化信号（NEW/UP/DOWN/DELTA）
   * 📌 变化点（What changed）
   * 🎯 影响（Why it matters，面向游戏业务）
   * ✅ 建议动作（What to do next）
   * 📎 证据（链接列表 + 关键摘录）

3. **观察池**

   * 不确定但值得关注的 3–5 条

4. **下周情报需求**

   * 建议重点盯的 3 个方向（体现"驱动决策"）

### 10.2 日报模板

1. **今日概览**：新增条目总数 + 各维度分布
2. **按维度分类列表**：每条含标题、来源、链接、一句话摘要
3. **🔥 重点关注**：含"竞品"或"政策"标签的条目高亮
4. **异常提醒**：源采集失败告警

### 10.3 专题模板

1. **主题定义与分析范围**（关键词 + 时间范围）
2. **时间线**（按日期排列关键事件）
3. **竞品对比**（各竞品在该主题上的动作）
4. **趋势判断**（LLM 结构化分析）
5. **建议动作**
6. **完整证据链**

---

## 11. 展示层设计（B + C 两层递进）

### 11.1 HTML 静态页渲染（v1 就做，成本低）

每次生成 Markdown 报告时，**同时输出一份 HTML**，用 Jinja2 共享数据、两套模板：

#### 设计要点

* **深色主题**（Dark Mode）：专业感强，面试演示效果好
* **卡片式布局**：每个主题一张卡片
* **彩色维度标签**：竞品=🔴红 / 技术=🔵蓝 / 政策=🟡黄 / 市场=🟢绿 / 舆情=🟣紫
* **变化信号徽章**：`NEW` `UP↑` `DOWN↓` `DELTA` 用不同颜色
* **顶部统计面板**：条目数、去重数、来源分布（Chart.js 饼图/柱状图）
* **证据链折叠**：默认收起，点击展开原文摘录和链接
* **响应式**：手机/平板/桌面均可阅读

#### 技术栈

* 模板引擎：Jinja2（与 Markdown 模板共用数据源）
* 样式：Vanilla CSS（一个 `style.css`，不引入框架）
* 图表：Chart.js（CDN 引入，零依赖）
* 输出：纯静态 HTML，浏览器直接打开，无需服务器

#### 命令行

```bash
# 默认同时输出 md + html
python scripts/build_report.py --type weekly --week 2026-W10

# 仅 markdown（如不需要 HTML）
python scripts/build_report.py --type weekly --week 2026-W10 --format md
```

### 11.2 Web Dashboard（v2 做，面试大加分）

用 **FastAPI** 搭建极简 Web 界面，直接读取 `intel.db`：

#### 路由设计

```
http://localhost:8080
├── /                → 首页：最新周报（HTML 渲染）
├── /daily           → 最新日报
├── /weekly          → 周报列表 + 详情
├── /topics          → 专题报告列表
├── /search?q=xxx    → 全文检索（SQLite FTS5）
├── /sources         → 源治理面板（各源状态/命中率）
└── /api/
    ├── /stats       → 统计数据 JSON
    ├── /items       → 条目查询 API
    └── /trends      → 趋势数据（热词变化/主题升降温）
```

#### 面试展示加分点

1. **全栈能力体现**：后端 API + 前端页面 + 数据层
2. **全文检索**：输入关键词可快速定位历史情报，体现数据可追溯
3. **源治理面板**：实时展示各源的健康度，体现工程化思维
4. **实时 Demo**：面试时打开浏览器直接演示，比截图有说服力

#### 技术栈

* 后端：FastAPI（轻量、自带 Swagger 文档）
* 前端：原生 HTML/CSS/JS（不引入前端框架，保持简单）
* 数据：直接读 `intel.db`（SQLite，无需额外数据库）

## 12. 错误处理与容错机制

| 场景 | 处理策略 |
|------|----------|
| 源抓取失败 | 记录 `status=error`，日报/周报面板显示"本期 X 个源采集失败" |
| LLM 调用超时 | 重试 2 次，仍失败则该 cluster 标记为"待人工补充"，不阻塞整体生成 |
| LLM 幻觉 | evidence 中的 `item_id` 必须在 items 表中存在，不存在则剔除该条 evidence |
| 聚类异常 | 当有效条目 <10 条时跳过聚类，直接按来源/维度分组 |
| 数据库写入失败 | 事务回滚 + 日志记录，不产出残缺报告 |

---

## 13. 验收标准（给 Codex 的"Done Definition"）

### 命令行入口

```bash
# 生成周报（同时输出 md + html）
python scripts/build_report.py --type weekly --week 2026-W10

# 生成日报
python scripts/build_report.py --type daily --date 2026-03-04

# 生成专题
python scripts/build_report.py --type topic --topic "AI Agent" --days 30

# 启动 Dashboard（v2）
python dashboard/app.py
```

### 量化验收标准

| 指标 | 标准 | 阶段 |
|------|------|------|
| 报告生成 | 对应路径下同时生成 `.md` 和 `.html` 文件 | v1 |
| HTML 可用 | `.html` 浏览器打开正常显示，样式/图表正确 | v1 |
| 数据入库 | `intel.db` 中写入 items/clusters/summaries/reports | v1 |
| 可复跑 | 同一输入得到结构一致输出（允许 LLM 文案有小差异） | v1 |
| 证据链 | 周报每个主题含 ≥3 条 evidence 链接，且 item_id 均有效 | v1 |
| 去重率 | 去重后条目数 < 原始条目数的 80%（否则源质量告警） | v1 |
| 生成耗时 | 全流程（日报 < 2 分钟，周报 < 10 分钟） | v1 |
| 维度覆盖 | 周报至少覆盖 5 个行业维度中的 3 个 | v1 |
| 聚类质量 | 随机抽 1 个 cluster，条目主题一致率 > 80% | v1 |
| Dashboard | `localhost:8080` 可访问，展示最新报告 | v2 |
| 全文检索 | Dashboard 搜索功能可按关键词定位历史条目 | v2 |
| 源治理 | Dashboard 展示各源状态和命中率 | v2 |

---

## 14. 里程碑（两周计划，适合面试节奏）

### 第 1 阶段（3–5 天）：MVP v1 — 跑通管线 + HTML 输出

* [ ] 源配置完成（14 个 RSS/API 源）
* [ ] 实现 `BaseSourceReader` 接口 + `TrendRadarReader`
* [ ] 读取 TrendRadar 数据 → 入库 items
* [ ] 三层去重完成
* [ ] 规则/KMeans 分组
* [ ] 游戏行业维度标注（基于关键词规则，v1 不用 LLM）
* [ ] 日报模板渲染成功（Markdown + HTML）
* [ ] 周报模板渲染成功（Markdown + HTML，稳定产出 1 期）
* [ ] HTML 报告样式完成（深色主题/卡片布局/维度标签/统计图表）

### 第 2 阶段（1 周）：MVP v2 — 提升质量 + Dashboard

* [ ] embedding + HDBSCAN 聚类
* [ ] 变化点追踪（对比上周）
* [ ] 主题命名优化
* [ ] 专题报告功能
* [ ] Web Dashboard 搭建（FastAPI + 前端页面）
* [ ] Dashboard 全文检索功能
* [ ] Dashboard 源治理面板
* [ ] 连续产出 2–3 期周报（作品集开始成型）
* [ ] 准备面试演示录屏/截图
* [ ] Docker 容器化部署（Dockerfile + docker-compose.yml，一键启动全套服务）

---

## 15. 给 Codex 的落地任务拆分（直接复制给它）

### v1 阶段任务

1. 实现 `BaseSourceReader` 接口，以及 `TrendRadarReader`（识别 TrendRadar 落盘数据位置与格式）
2. 实现备用的 `FeedparserReader`（feedparser + trafilatura）
3. 实现 `items` 入库与快照保存
4. 实现三层去重（URL 精确 → rapidfuzz 标题 → simhash 内容）
5. 实现聚类（v1：KMeans）
6. 实现游戏行业维度分类（v1：关键词规则）
7. 实现 LLM 主题摘要（强制 JSON 输出 + evidence 硬校验）
8. 实现 Jinja2 日报/周报渲染到 `notes/reports/`（同时输出 Markdown + HTML）
9. 实现 HTML 报告模板（深色主题/卡片布局/维度彩色标签/Chart.js 统计图表）
10. 实现统计面板（stats_json）
11. 实现错误处理与容错（源失败/LLM 超时/聚类异常）
12. README：一条命令生成报告 + 示例输出

### v2 阶段任务

13. 升级聚类（HDBSCAN + embedding）
14. 实现变化点追踪
15. 实现专题报告功能
16. 实现游戏行业维度分类 v2（LLM 辅助）
17. 搭建 FastAPI Web Dashboard（路由 + 页面模板）
18. 实现 Dashboard 全文检索（基于 SQLite FTS5）
19. 实现 Dashboard 源治理面板（各源状态/命中率/重复率）
20. Dashboard 前端页面（深色主题 + 响应式布局）
21. Docker 容器化（Dockerfile + docker-compose.yml，含 report-builder / ollama / dashboard 三个服务，一键部署）

---

## 16. TrendRadar 对接说明（已确认）

### 数据路径

```
/Users/zorro/TrendRadar/output/
├── news/
│   ├── 2026-02-21.db          # 热榜 SQLite（按日期）
│   └── 2026-02-26.db          # 最新热榜库
├── rss/
│   └── 2026-02-26.db          # RSS SQLite（按日期）
└── html/
    ├── 2026-02-26/11-08.html  # HTML 报告
    └── latest/current.html    # 最新报告
```

**规律**：每日一个 SQLite 文件，按日期命名（`YYYY-MM-DD.db`），热榜和 RSS 分开存储。

### 热榜库表结构（news）

**主表 `news_items`**（当前 255 条，11 个平台）：

| 字段 | 类型 | 映射到 items 表 |
|------|------|----------------|
| `id` | INTEGER PK | — |
| `title` | TEXT | → `title` |
| `platform_id` | TEXT | → `source`（如 zhihu, weibo 等） |
| `rank` | INTEGER | — （排名信息，可用于权重计算） |
| `url` | TEXT | → `url` |
| `mobile_url` | TEXT | — |
| `first_crawl_time` | DATETIME | → `fetched_at` |
| `last_crawl_time` | DATETIME | — |
| `crawl_count` | INTEGER | — |
| `created_at` | DATETIME | → `published_at`（近似） |
| `updated_at` | DATETIME | — |

**辅助表**：`platforms`、`rank_history`、`crawl_records`、`crawl_source_status`、`title_changes`、`period_executions`

### RSS 库表结构（rss）

**主表 `rss_items`**（当前 23 条，2 个 feed）：

| 字段 | 类型 | 映射到 items 表 |
|------|------|----------------|
| `id` | INTEGER PK | — |
| `title` | TEXT | → `title` |
| `feed_id` | TEXT | → `source`（如 ruanyifeng） |
| `url` | TEXT | → `url` |
| `published_at` | DATETIME | → `published_at` |
| `summary` | TEXT | → `content_text` |
| `author` | TEXT | — |
| `first_crawl_time` | DATETIME | → `fetched_at` |
| `last_crawl_time` | DATETIME | — |
| `crawl_count` | INTEGER | — |
| `created_at` | DATETIME | — |
| `updated_at` | DATETIME | — |

**辅助表**：`rss_feeds`、`rss_crawl_records`、`rss_crawl_status`、`rss_push_records`

### TrendRadarReader 读取逻辑

```python
class TrendRadarReader(BaseSourceReader):
    """读取 TrendRadar 的 SQLite 日志库"""

    def __init__(self, base_dir: str = "/Users/zorro/TrendRadar/output"):
        self.news_dir = os.path.join(base_dir, "news")
        self.rss_dir = os.path.join(base_dir, "rss")

    def fetch_items(self, since: date, until: date) -> list[RawItem]:
        items = []
        for d in date_range(since, until):
            db_name = f"{d.isoformat()}.db"
            # 读取热榜
            news_db = os.path.join(self.news_dir, db_name)
            if os.path.exists(news_db):
                items += self._read_news_db(news_db)
            # 读取 RSS
            rss_db = os.path.join(self.rss_dir, db_name)
            if os.path.exists(rss_db):
                items += self._read_rss_db(rss_db)
        return items

    def _read_news_db(self, db_path: str) -> list[RawItem]:
        """SELECT title, platform_id, rank, url, first_crawl_time, created_at
           FROM news_items"""
        ...

    def _read_rss_db(self, db_path: str) -> list[RawItem]:
        """SELECT title, feed_id, url, published_at, summary, author, first_crawl_time
           FROM rss_items"""
        ...
```

### 当前数据样本

| 来源 | 示例 |
|------|------|
| 热榜 (zhihu) | 标题="为什么春节档电影的票房会比其他档期好呢？"，rank=20 |
| RSS (ruanyifeng) | 标题="智谱旗舰 GLM-5 实测：对比 Opus 4.6 和 GPT-5.3-Codex"，published_at=2026-02-12 |

### 注意事项

* **热榜数据没有正文**（只有标题和 URL），`content_text` 需要后续用 `trafilatura` 抓取（可选，v2 再做）
* **RSS 数据有 summary**，可直接作为 `content_text`
* **热榜的 `platform_id` 是通用热榜**（zhihu, weibo 等），不一定是游戏/AI 相关——需要在去重后、聚类前做**关键词过滤或维度标注**来筛选相关条目
* 热榜的 `rank` 可用于加权，排名越靠前权重越高

### 备用方案

如果 TrendRadar 对接有阻碍，可随时切换到 `FeedparserReader`：

```yaml
# report_builder.yaml
reader:
  type: feedparser  # 或 trendradar
```

---

## 开发就绪状态 ✅

本方案所有待确认项已全部落实：

* ✅ TrendRadar 数据结构已确认（两套 SQLite，字段映射完成）
* ✅ 信息源策略已确定（14 个纯 RSS/API 源）
* ✅ 展示层已确定（v1: HTML 静态页，v2: Web Dashboard）
* ✅ 游戏行业分析框架已定义（五维度）
* ✅ 数据库设计、去重策略、验收标准均已量化
* ✅ Codex 任务拆分完成（v1: 12 项，v2: 8 项）

**可以进入开发。**

