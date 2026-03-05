-- ============================================
-- 情报周报系统数据库初始化脚本
-- SQLite + FTS5 全文搜索
-- ============================================

-- 启用外键约束
PRAGMA foreign_keys = ON;

-- ============================================
-- 1. items 表 - 原始/清洗后数据条目
-- ============================================
CREATE TABLE IF NOT EXISTS items (
    -- 主键: 系统生成的UUID
    item_id TEXT PRIMARY KEY NOT NULL,

    -- 内容信息
    url TEXT NOT NULL,                          -- 原始URL
    title TEXT NOT NULL,                        -- 标题
    content_text TEXT NOT NULL,                 -- 纯文本内容（去HTML）
    content_hash TEXT NOT NULL,                 -- 内容SimHash指纹（用于去重）

    -- 来源信息
    source TEXT NOT NULL,                       -- 数据源名称（如 trendradar, rss）
    source_weight REAL DEFAULT 1.0,             -- 来源权重 (0.0-10.0)

    -- 时间信息
    published_at DATETIME NOT NULL,             -- 内容发布时间
    fetched_at DATETIME DEFAULT CURRENT_TIMESTAMP,  -- 系统采集时间

    -- 语言和分类
    lang TEXT DEFAULT 'zh',                     -- 语言代码 (zh/en/ja/ko)
    category TEXT,                              -- 自动分类标签

    -- 处理状态: pending(待处理) / clustered(已聚类) / summarized(已摘要) / failed(失败)
    status TEXT DEFAULT 'pending',

    -- 质量评分 (0.0-1.0)
    quality_score REAL DEFAULT 0.0,

    -- 去重标记
    is_duplicate BOOLEAN DEFAULT FALSE,         -- 是否为重复项
    duplicate_of TEXT,                          -- 指向原始项的item_id

    -- 特征提取结果 (JSON格式)
    keywords TEXT,                              -- 关键词列表 ["word1", "word2"]
    entities TEXT,                              -- 命名实体 [{"type": "ORG", "name": "..."}]
    embedding TEXT,                             -- 向量表示（用于聚类）

    -- 元数据 (JSON格式，存储原始数据的额外信息)
    metadata TEXT DEFAULT '{}',

    -- 原始数据关联
    raw_data TEXT,                              -- 原始数据备份（JSON）

    -- 更新时间
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- items 表索引
CREATE INDEX IF NOT EXISTS idx_items_published_at ON items(published_at);
CREATE INDEX IF NOT EXISTS idx_items_fetched_at ON items(fetched_at);
CREATE INDEX IF NOT EXISTS idx_items_source ON items(source);
CREATE INDEX IF NOT EXISTS idx_items_status ON items(status);
CREATE INDEX IF NOT EXISTS idx_items_category ON items(category);
CREATE INDEX IF NOT EXISTS idx_items_content_hash ON items(content_hash);
CREATE INDEX IF NOT EXISTS idx_items_is_duplicate ON items(is_duplicate) WHERE is_duplicate = FALSE;
CREATE INDEX IF NOT EXISTS idx_items_lang ON items(lang);

-- 复合索引：按时间范围和状态查询（聚类任务常用）
CREATE INDEX IF NOT EXISTS idx_items_time_status ON items(published_at, status);

-- 复合索引：按分类和时间查询
CREATE INDEX IF NOT EXISTS idx_items_cat_time ON items(category, published_at);

-- ============================================
-- 2. FTS5 全文搜索虚拟表
-- ============================================
-- 使用 external content 模式，与 items 表同步
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
    title,              -- 标题（可搜索）
    content_text,       -- 内容（可搜索）
    content=items,      -- 关联的源表
    content_rowid=rowid   -- 关联的rowid列
);

-- FTS5 触发器：自动同步 items 表变更到 items_fts

-- 插入时同步
CREATE TRIGGER IF NOT EXISTS items_ai AFTER INSERT ON items BEGIN
    INSERT INTO items_fts(rowid, title, content_text)
    VALUES (new.rowid, new.title, new.content_text);
END;

-- 删除时同步
CREATE TRIGGER IF NOT EXISTS items_ad AFTER DELETE ON items BEGIN
    INSERT INTO items_fts(items_fts, rowid, title, content_text)
    VALUES ('delete', old.rowid, old.title, old.content_text);
END;

-- 更新时同步
CREATE TRIGGER IF NOT EXISTS items_au AFTER UPDATE ON items BEGIN
    INSERT INTO items_fts(items_fts, rowid, title, content_text)
    VALUES ('delete', old.rowid, old.title, old.content_text);
    INSERT INTO items_fts(rowid, title, content_text)
    VALUES (new.rowid, new.title, new.content_text);
END;

-- ============================================
-- 3. clusters 表 - 主题聚类结果
-- ============================================
CREATE TABLE IF NOT EXISTS clusters (
    -- 主键: 聚类唯一ID
    cluster_id TEXT PRIMARY KEY NOT NULL,

    -- 时间标识（用于周报组织）
    week TEXT NOT NULL,                         -- 所属周，格式: YYYY-WW (如 2024-09)

    -- 聚类标签和分类
    topic_label TEXT NOT NULL,                  -- 主题标签（LLM生成或关键词提取）
    category TEXT,                              -- 分类（如: 竞品动态, 行业趋势, 政策监管）

    -- 聚类成员 (JSON格式)
    item_ids TEXT NOT NULL,                     -- 成员item_id列表 ["uuid1", "uuid2", ...]

    -- 聚类特征
    keywords TEXT,                              -- 主题关键词 ["keyword1", "keyword2"]
    centroid TEXT,                              -- 簇中心向量（JSON数组）

    -- 时间范围
    start_time DATETIME,                        -- 最早内容时间
    end_time DATETIME,                          -- 最晚内容时间

    -- 热度信号 (JSON格式)
    trend_signal TEXT,                          -- 热度信号 {heat_score: 0.x, factors: {...}}

    -- 来源分布 (JSON格式)
    source_distribution TEXT DEFAULT '{}',      -- {source_name: count}

    -- 情感分布 (JSON格式)
    sentiment_distribution TEXT DEFAULT '{}',   -- {positive: n, negative: n, neutral: n}

    -- 报告关联
    report_type TEXT,                           -- 关联的报告类型 (daily/weekly/topic)
    is_featured BOOLEAN DEFAULT FALSE,          -- 是否重点报道

    -- 关联的摘要ID
    summary_id TEXT,                            -- 关联的 summary 表记录

    -- 元数据
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- clusters 表索引
CREATE INDEX IF NOT EXISTS idx_clusters_week ON clusters(week);
CREATE INDEX IF NOT EXISTS idx_clusters_category ON clusters(category);
CREATE INDEX IF NOT EXISTS idx_clusters_report_type ON clusters(report_type);
CREATE INDEX IF NOT EXISTS idx_clusters_is_featured ON clusters(is_featured) WHERE is_featured = TRUE;
CREATE INDEX IF NOT EXISTS idx_clusters_summary_id ON clusters(summary_id);
CREATE INDEX IF NOT EXISTS idx_clusters_time_range ON clusters(start_time, end_time);

-- 复合索引：按周和分类查询
CREATE INDEX IF NOT EXISTS idx_clusters_week_cat ON clusters(week, category);

-- ============================================
-- 4. summaries 表 - LLM分析摘要
-- ============================================
CREATE TABLE IF NOT EXISTS summaries (
    -- 主键: 摘要唯一ID
    summary_id TEXT PRIMARY KEY NOT NULL,

    -- 外键: 关联的聚类
    cluster_id TEXT NOT NULL,

    -- 时间标识
    week TEXT NOT NULL,                         -- 所属周，格式: YYYY-WW

    -- 分类
    category TEXT,                              -- 主题分类

    -- 内容摘要 (JSON格式)
    -- what_changed: 变化描述
    -- why_it_matters: 重要性说明
    -- actions: 建议行动
    -- evidence: 证据引用
    what_changed TEXT NOT NULL,                 -- [{"aspect": "...", "description": "..."}]
    why_it_matters TEXT NOT NULL,               -- [{"point": "...", "impact": "..."}]
    actions TEXT,                               -- [{"action": "...", "priority": "high/medium/low"}]
    evidence TEXT,                              -- [{"item_id": "...", "quote": "..."}]

    -- 简短摘要（一句话）
    short_summary TEXT,                         -- 50字以内摘要

    -- 详细摘要
    detailed_summary TEXT,                      -- 500字以内详细摘要

    -- 关键要点
    key_points TEXT,                            -- ["point1", "point2", ...]

    -- 情感分析
    overall_sentiment TEXT,                     -- positive/negative/neutral/mixed
    sentiment_score REAL,                       -- -1.0 到 1.0
    sentiment_confidence REAL,                  -- 0.0 到 1.0

    -- 洞察提取
    insights TEXT,                              -- [{"type": "...", "content": "...", "importance": 1-5}]

    -- 提及的竞品和产品
    mentioned_competitors TEXT,                 -- ["competitor1", "competitor2"]
    mentioned_products TEXT,                    -- ["product1", "product2"]

    -- 紧急程度
    urgency_level TEXT DEFAULT 'normal',        -- low/normal/high/urgent

    -- LLM元数据
    llm_model TEXT NOT NULL,                    -- 使用的模型名称
    prompt_version TEXT,                        -- Prompt版本
    tokens_used INTEGER DEFAULT 0,              -- 消耗的token数
    processing_time_ms INTEGER DEFAULT 0,       -- 处理耗时（毫秒）

    -- 时间戳
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- summaries 表索引
CREATE INDEX IF NOT EXISTS idx_summaries_cluster_id ON summaries(cluster_id);
CREATE INDEX IF NOT EXISTS idx_summaries_week ON summaries(week);
CREATE INDEX IF NOT EXISTS idx_summaries_category ON summaries(category);
CREATE INDEX IF NOT EXISTS idx_summaries_urgency ON summaries(urgency_level);
CREATE INDEX IF NOT EXISTS idx_summaries_sentiment ON summaries(overall_sentiment);

-- 外键约束
CREATE INDEX IF NOT EXISTS idx_summaries_cluster_week ON summaries(cluster_id, week);

-- ============================================
-- 5. reports 表 - 报告产物
-- ============================================
CREATE TABLE IF NOT EXISTS reports (
    -- 主键: 报告唯一ID
    report_id TEXT PRIMARY KEY NOT NULL,

    -- 报告类型: daily(日报) / weekly(周报) / topic(专题)
    report_type TEXT NOT NULL,

    -- 报告周期
    period TEXT NOT NULL,                       -- 周期标识，如: 2024-03-04 (日报) / 2024-W09 (周报)
    period_start DATETIME NOT NULL,             -- 周期开始时间
    period_end DATETIME NOT NULL,               -- 周期结束时间

    -- 报告标题
    title TEXT NOT NULL,
    subtitle TEXT,                              -- 副标题

    -- 输出文件路径
    markdown_path TEXT,                         -- Markdown文件路径
    html_path TEXT,                             -- HTML文件路径

    -- 统计信息 (JSON格式)
    stats_json TEXT DEFAULT '{}',               -- {total_items: n, total_clusters: n, sources: [...]}

    -- 报告结构
    sections TEXT,                              -- 章节结构 [{"title": "...", "content": "..."}]

    -- 重点聚类
    featured_clusters TEXT,                     -- ["cluster_id1", "cluster_id2"]

    -- 状态: pending / generating / completed / failed
    status TEXT DEFAULT 'pending',

    -- 错误信息
    error_message TEXT,

    -- 配置快照 (JSON格式)
    config_snapshot TEXT DEFAULT '{}',          -- 生成时的配置

    -- 时间戳
    generated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- reports 表索引
CREATE INDEX IF NOT EXISTS idx_reports_type ON reports(report_type);
CREATE INDEX IF NOT EXISTS idx_reports_period ON reports(period);
CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status);
CREATE INDEX IF NOT EXISTS idx_reports_generated_at ON reports(generated_at);

-- 复合索引：按类型和周期查询
CREATE INDEX IF NOT EXISTS idx_reports_type_period ON reports(report_type, period);

-- ============================================
-- 6. 数据库元数据表
-- ============================================
CREATE TABLE IF NOT EXISTS db_metadata (
    key TEXT PRIMARY KEY NOT NULL,
    value TEXT,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 插入版本信息
INSERT OR REPLACE INTO db_metadata (key, value, updated_at)
VALUES ('schema_version', '001', CURRENT_TIMESTAMP);

INSERT OR REPLACE INTO db_metadata (key, value, updated_at)
VALUES ('created_at', datetime('now'), CURRENT_TIMESTAMP);

INSERT OR REPLACE INTO db_metadata (key, value, updated_at)
VALUES ('fts_enabled', 'true', CURRENT_TIMESTAMP);

-- ============================================
-- 7. 视图：方便查询的封装
-- ============================================

-- 活跃项目视图（非重复、质量达标）
CREATE VIEW IF NOT EXISTS v_active_items AS
SELECT *
FROM items
WHERE is_duplicate = FALSE
  AND quality_score >= 0.3
  AND status != 'failed';

-- 热点聚类视图（按热度排序）
CREATE VIEW IF NOT EXISTS v_hot_clusters AS
SELECT
    c.*,
    json_extract(c.trend_signal, '$.heat_score') as heat_score,
    json_array_length(c.item_ids) as item_count
FROM clusters c
ORDER BY heat_score DESC;

-- 报告统计视图
CREATE VIEW IF NOT EXISTS v_report_stats AS
SELECT
    r.report_id,
    r.report_type,
    r.period,
    r.title,
    r.status,
    json_extract(r.stats_json, '$.total_items') as total_items,
    json_extract(r.stats_json, '$.total_clusters') as total_clusters,
    r.generated_at
FROM reports r
ORDER BY r.generated_at DESC;

-- ============================================
-- 8. 初始化完成
-- ============================================
