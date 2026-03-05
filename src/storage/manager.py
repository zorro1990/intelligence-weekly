"""
StorageManager - 数据库管理类

提供 SQLite 数据库的完整操作接口，包括：
- 数据库初始化和迁移
- CRUD 操作
- 批量插入/更新
- FTS5 全文搜索
- 事务管理
"""

import json
import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Tuple, Union

from sqlalchemy import create_engine, text, func
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.exc import SQLAlchemyError, IntegrityError

from src.storage.models import (
    Base, Item, Cluster, Summary, Report, DBMetadata,
    ItemStatus, ReportType, ReportStatus, UrgencyLevel, Sentiment
)

# 配置日志
logger = logging.getLogger(__name__)


class StorageError(Exception):
    """存储层基础异常"""
    pass


class StorageManager:
    """
    存储管理器

    管理 SQLite 数据库连接，提供数据持久化、查询和全文搜索功能。
    支持连接池和事务管理。
    """

    def __init__(self, db_path: str, echo: bool = False):
        """
        初始化存储管理器

        Args:
            db_path: 数据库文件路径
            echo: 是否输出 SQL 语句（调试用）
                   注意: 生产环境强制禁用，可通过 DB_DEBUG=true 环境变量启用
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        # 安全检查: 生产环境强制禁用 SQL 调试输出
        # 防止敏感信息泄露（如 SQL 语句中的参数）
        app_env = os.getenv("APP_ENV") or os.getenv("ENV", "development")
        is_production = app_env == "production"
        db_debug = os.getenv("DB_DEBUG", "false").lower() == "true"

        # 生产环境强制禁用 echo，非生产环境可通过 DB_DEBUG 启用
        if is_production:
            effective_echo = False
            if echo:
                logger.warning("SQL echo disabled in production environment for security")
        else:
            effective_echo = echo or db_debug

        # 创建 SQLAlchemy 引擎
        # SQLite 特定配置：
        # - check_same_thread=False: 允许多线程访问
        # - timeout=30: 连接超时时间
        # - isolation_level=None: 使用自动提交模式，手动控制事务
        self.engine = create_engine(
            f"sqlite:///{db_path}",
            echo=effective_echo,
            connect_args={
                "check_same_thread": False,
                "timeout": 30,
            },
            pool_pre_ping=True,  # 连接前 ping 检测
            pool_recycle=3600,   # 连接回收时间
        )

        # 创建会话工厂
        self.SessionLocal = sessionmaker(
            bind=self.engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )

        # 原始 SQLite 连接（用于 FTS5 等特定操作）
        self._raw_conn: Optional[sqlite3.Connection] = None

        logger.info(f"StorageManager initialized with database: {db_path}")

    # ============================================
    # 上下文管理器
    # ============================================

    @contextmanager
    def session(self) -> Generator[Session, None, None]:
        """
        数据库会话上下文管理器

        自动处理事务提交和回滚。

        Example:
            with storage.session() as db:
                db.add(item)
                # 自动提交
        """
        db = self.SessionLocal()
        try:
            yield db
            db.commit()
        except SQLAlchemyError as e:
            db.rollback()
            logger.error(f"Database transaction failed: {e}")
            raise StorageError(f"Transaction failed: {e}") from e
        finally:
            db.close()

    @contextmanager
    def raw_connection(self) -> Generator[sqlite3.Connection, None, None]:
        """
        原始 SQLite 连接上下文管理器

        用于执行 FTS5 等 SQLAlchemy 不直接支持的操作。
        """
        conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            timeout=30,
        )
        conn.row_factory = sqlite3.Row
        try:
            # 启用外键约束
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn
            conn.commit()
        except sqlite3.Error as e:
            conn.rollback()
            logger.error(f"Raw SQLite operation failed: {e}")
            raise StorageError(f"SQLite operation failed: {e}") from e
        finally:
            conn.close()

    # ============================================
    # 初始化和迁移
    # ============================================

    def init_schema(self, migration_file: Optional[str] = None) -> None:
        """
        初始化数据库表结构

        Args:
            migration_file: 可选的 SQL 迁移文件路径
        """
        if migration_file and Path(migration_file).exists():
            # 使用 SQL 文件初始化
            self._execute_sql_file(migration_file)
            logger.info(f"Database schema initialized from {migration_file}")
        else:
            # 使用 SQLAlchemy ORM 创建表
            Base.metadata.create_all(bind=self.engine)
            logger.info("Database schema initialized using SQLAlchemy ORM")

        # 验证 FTS5 支持
        self._verify_fts5_support()

    def _execute_sql_file(self, filepath: str) -> None:
        """执行 SQL 文件"""
        with open(filepath, 'r', encoding='utf-8') as f:
            sql = f.read()

        with self.raw_connection() as conn:
            conn.executescript(sql)

    def _verify_fts5_support(self) -> bool:
        """验证 SQLite 是否支持 FTS5"""
        with self.raw_connection() as conn:
            cursor = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='items_fts'"
            )
            result = cursor.fetchone()
            if result:
                logger.info("FTS5 virtual table 'items_fts' is ready")
                return True
            else:
                logger.warning("FTS5 virtual table 'items_fts' not found")
                return False

    def get_schema_version(self) -> Optional[str]:
        """获取当前数据库 Schema 版本"""
        try:
            with self.session() as db:
                metadata = db.query(DBMetadata).filter_by(key="schema_version").first()
                return metadata.value if metadata else None
        except SQLAlchemyError:
            return None

    # ============================================
    # Item 操作
    # ============================================

    def save_item(self, item: Item) -> str:
        """
        保存单个 Item

        Args:
            item: Item ORM 对象

        Returns:
            保存的 item_id
        """
        with self.session() as db:
            db.merge(item)  # merge 处理已存在的情况
            logger.debug(f"Saved item: {item.item_id}")
            return item.item_id

    def save_items(self, items: List[Item]) -> int:
        """
        批量保存 Items

        Args:
            items: Item ORM 对象列表

        Returns:
            成功保存的数量
        """
        if not items:
            return 0

        with self.session() as db:
            for item in items:
                db.merge(item)
            logger.info(f"Batch saved {len(items)} items")
            return len(items)

    def get_item(self, item_id: str) -> Optional[Item]:
        """
        根据 ID 获取 Item

        Args:
            item_id: 条目 ID

        Returns:
            Item 对象或 None
        """
        with self.session() as db:
            return db.query(Item).filter_by(item_id=item_id).first()

    def get_items_by_timerange(
        self,
        start: datetime,
        end: datetime,
        status: Optional[str] = None,
        category: Optional[str] = None,
        source: Optional[str] = None,
        limit: int = 1000,
        offset: int = 0,
    ) -> List[Item]:
        """
        按时间范围获取 Items

        Args:
            start: 开始时间
            end: 结束时间
            status: 可选的状态过滤
            category: 可选的分类过滤
            source: 可选的数据源过滤
            limit: 返回数量限制
            offset: 分页偏移

        Returns:
            Item 列表
        """
        with self.session() as db:
            query = db.query(Item).filter(
                Item.published_at >= start,
                Item.published_at <= end
            )

            if status:
                query = query.filter_by(status=status)
            if category:
                query = query.filter_by(category=category)
            if source:
                query = query.filter_by(source=source)

            return query.order_by(Item.published_at.desc()).offset(offset).limit(limit).all()

    def count_items_by_timerange(
        self,
        start: datetime,
        end: datetime,
        status: Optional[str] = None,
        category: Optional[str] = None,
        source: Optional[str] = None,
        min_quality: Optional[float] = None,
    ) -> int:
        """Count items for the same filter surface as get_items_by_timerange."""
        with self.session() as db:
            query = db.query(Item).filter(
                Item.published_at >= start,
                Item.published_at <= end,
            )

            if status:
                query = query.filter_by(status=status)
            if category:
                query = query.filter_by(category=category)
            if source:
                query = query.filter_by(source=source)
            if min_quality is not None:
                query = query.filter(Item.quality_score >= min_quality)

            return query.count()

    def update_item_status(
        self,
        item_id: str,
        status: str,
        **kwargs
    ) -> bool:
        """
        更新 Item 状态

        Args:
            item_id: 条目 ID
            status: 新状态
            **kwargs: 其他要更新的字段

        Returns:
            是否更新成功
        """
        with self.session() as db:
            item = db.query(Item).filter_by(item_id=item_id).first()
            if not item:
                return False

            item.status = status
            for key, value in kwargs.items():
                if hasattr(item, key):
                    setattr(item, key, value)

            item.updated_at = datetime.utcnow()
            return True

    def get_duplicate_by_hash(self, content_hash: str) -> Optional[Item]:
        """
        根据内容哈希查找重复项

        Args:
            content_hash: SimHash 指纹

        Returns:
            已存在的 Item 或 None
        """
        with self.session() as db:
            return db.query(Item).filter_by(content_hash=content_hash).first()

    def mark_duplicate(self, item_id: str, duplicate_of: str) -> bool:
        """
        标记条目为重复项

        Args:
            item_id: 要标记的条目 ID
            duplicate_of: 原始条目 ID

        Returns:
            是否标记成功
        """
        return self.update_item_status(
            item_id,
            status=ItemStatus.PENDING.value,
            is_duplicate=True,
            duplicate_of=duplicate_of
        )

    # ============================================
    # FTS5 全文搜索
    # ============================================

    def search_items(
        self,
        query: str,
        limit: int = 100,
        offset: int = 0,
        highlight: bool = True
    ) -> List[Dict[str, Any]]:
        """
        FTS5 全文搜索

        Args:
            query: 搜索关键词
            limit: 返回数量限制
            offset: 分页偏移
            highlight: 是否返回高亮片段

        Returns:
            搜索结果列表，包含 item 信息和匹配排名
        """
        # 处理搜索查询（添加通配符支持）
        search_query = self._escape_fts_query(query)

        with self.raw_connection() as conn:
            if highlight:
                sql = """
                    SELECT
                        i.*,
                        rank,
                        snippet(items_fts, 0, '<mark>', '</mark>', '...', 32) as title_snippet,
                        snippet(items_fts, 1, '<mark>', '</mark>', '...', 128) as content_snippet
                    FROM items_fts
                    JOIN items i ON items_fts.rowid = i.rowid
                    WHERE items_fts MATCH ?
                    ORDER BY rank
                    LIMIT ? OFFSET ?
                """
            else:
                sql = """
                    SELECT
                        i.*,
                        rank
                    FROM items_fts
                    JOIN items i ON items_fts.rowid = i.rowid
                    WHERE items_fts MATCH ?
                    ORDER BY rank
                    LIMIT ? OFFSET ?
                """

            cursor = conn.execute(sql, (search_query, limit, offset))
            rows = cursor.fetchall()

            results = []
            for row in rows:
                result = dict(row)
                # 解析 JSON 字段
                for key in ['keywords', 'entities', 'embedding', 'metadata', 'raw_data']:
                    if key in result and result[key]:
                        try:
                            result[key] = json.loads(result[key])
                        except json.JSONDecodeError:
                            pass
                results.append(result)

            return results

    def search_items_count(self, query: str) -> int:
        """
        获取 FTS 搜索结果总数

        Args:
            query: 搜索关键词

        Returns:
            匹配结果数量
        """
        search_query = self._escape_fts_query(query)

        with self.raw_connection() as conn:
            cursor = conn.execute(
                "SELECT COUNT(*) FROM items_fts WHERE items_fts MATCH ?",
                (search_query,)
            )
            return cursor.fetchone()[0]

    def _escape_fts_query(self, query: str) -> str:
        """
        转义 FTS5 查询字符串

        处理特殊字符，支持简单的布尔查询。
        安全性：防止SQL注入和FTS5查询注入。
        """
        import re

        # 限制查询长度，防止DoS
        max_query_length = 200
        if len(query) > max_query_length:
            query = query[:max_query_length]

        # 移除或转义危险字符
        # FTS5特殊字符: " * ( ) AND OR NOT NEAR
        # 只允许字母、数字、中文、空格和基本标点
        query = re.sub(r'[^\w\s\u4e00-\u9fff\-\.]', '', query)

        if not query.strip():
            return '""'

        # 转义双引号（用于短语匹配）
        query = query.replace('"', '""')

        # 如果包含空格，添加通配符支持
        if ' ' in query and 'AND' not in query.upper() and 'OR' not in query.upper():
            # 简单空格分割，使用 AND 连接
            terms = [term.strip() for term in query.split() if term.strip()]
            if len(terms) > 1:
                return ' AND '.join(f'"{term}"' for term in terms)

        return f'"{query}"'

    def rebuild_fts_index(self) -> None:
        """重建 FTS5 索引"""
        with self.raw_connection() as conn:
            conn.execute("INSERT INTO items_fts(items_fts) VALUES('rebuild')")
            logger.info("FTS5 index rebuilt")

    def optimize_fts_index(self) -> None:
        """优化 FTS5 索引"""
        with self.raw_connection() as conn:
            conn.execute("INSERT INTO items_fts(items_fts) VALUES('optimize')")
            logger.info("FTS5 index optimized")

    # ============================================
    # Cluster 操作
    # ============================================

    def save_cluster(self, cluster: Cluster) -> str:
        """
        保存单个 Cluster

        Args:
            cluster: Cluster ORM 对象

        Returns:
            保存的 cluster_id
        """
        with self.session() as db:
            db.merge(cluster)
            logger.debug(f"Saved cluster: {cluster.cluster_id}")
            return cluster.cluster_id

    def save_clusters(self, clusters: List[Cluster]) -> int:
        """
        批量保存 Clusters

        Args:
            clusters: Cluster ORM 对象列表

        Returns:
            成功保存的数量
        """
        if not clusters:
            return 0

        with self.session() as db:
            for cluster in clusters:
                db.merge(cluster)
            logger.info(f"Batch saved {len(clusters)} clusters")
            return len(clusters)

    def get_cluster(self, cluster_id: str) -> Optional[Cluster]:
        """
        根据 ID 获取 Cluster

        Args:
            cluster_id: 聚类 ID

        Returns:
            Cluster 对象或 None
        """
        with self.session() as db:
            return db.query(Cluster).filter_by(cluster_id=cluster_id).first()

    def get_clusters_by_week(
        self,
        week: str,
        category: Optional[str] = None,
        is_featured: Optional[bool] = None,
    ) -> List[Cluster]:
        """
        按周获取 Clusters

        Args:
            week: 周标识 (YYYY-WW)
            category: 可选的分类过滤
            is_featured: 可选的重点标记过滤

        Returns:
            Cluster 列表
        """
        with self.session() as db:
            query = db.query(Cluster).filter_by(week=week)

            if category:
                query = query.filter_by(category=category)
            if is_featured is not None:
                query = query.filter_by(is_featured=is_featured)

            return query.order_by(Cluster.created_at.desc()).all()

    def get_clusters_by_report_type(
        self,
        report_type: str,
        start: datetime,
        end: datetime,
    ) -> List[Cluster]:
        """
        按报告类型和时间范围获取 Clusters

        Args:
            report_type: 报告类型 (daily/weekly/topic)
            start: 开始时间
            end: 结束时间

        Returns:
            Cluster 列表
        """
        with self.session() as db:
            return db.query(Cluster).filter(
                Cluster.report_type == report_type,
                Cluster.start_time >= start,
                Cluster.end_time <= end
            ).order_by(Cluster.created_at.desc()).all()

    def get_hot_clusters(
        self,
        week: str,
        limit: int = 10,
        min_heat_score: float = 0.0
    ) -> List[Cluster]:
        """
        获取热点聚类（按热度排序）

        Args:
            week: 周标识
            limit: 返回数量
            min_heat_score: 最小热度分数

        Returns:
            Cluster 列表
        """
        with self.session() as db:
            # 使用原生 SQL 查询 JSON 字段
            sql = text("""
                SELECT * FROM clusters
                WHERE week = :week
                  AND json_extract(trend_signal, '$.heat_score') >= :min_score
                ORDER BY json_extract(trend_signal, '$.heat_score') DESC
                LIMIT :limit
            """)
            result = db.execute(sql, {
                "week": week,
                "min_score": min_heat_score,
                "limit": limit
            })

            # 转换为 ORM 对象
            clusters = []
            for row in result:
                cluster = Cluster(
                    cluster_id=row.cluster_id,
                    week=row.week,
                    topic_label=row.topic_label,
                    category=row.category,
                    item_ids=json.loads(row.item_ids) if row.item_ids else [],
                    keywords=json.loads(row.keywords) if row.keywords else [],
                    centroid=json.loads(row.centroid) if row.centroid else None,
                    start_time=row.start_time,
                    end_time=row.end_time,
                    trend_signal=json.loads(row.trend_signal) if row.trend_signal else {},
                    source_distribution=json.loads(row.source_distribution) if row.source_distribution else {},
                    sentiment_distribution=json.loads(row.sentiment_distribution) if row.sentiment_distribution else {},
                    report_type=row.report_type,
                    is_featured=row.is_featured,
                    summary_id=row.summary_id,
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                )
                clusters.append(cluster)

            return clusters

    def update_cluster_summary(self, cluster_id: str, summary_id: str) -> bool:
        """
        更新 Cluster 关联的 Summary

        Args:
            cluster_id: 聚类 ID
            summary_id: 摘要 ID

        Returns:
            是否更新成功
        """
        with self.session() as db:
            cluster = db.query(Cluster).filter_by(cluster_id=cluster_id).first()
            if not cluster:
                return False

            cluster.summary_id = summary_id
            cluster.updated_at = datetime.utcnow()
            return True

    # ============================================
    # Summary 操作
    # ============================================

    def save_summary(self, summary: Summary) -> str:
        """
        保存单个 Summary

        Args:
            summary: Summary ORM 对象

        Returns:
            保存的 summary_id
        """
        with self.session() as db:
            db.merge(summary)
            logger.debug(f"Saved summary: {summary.summary_id}")
            return summary.summary_id

    def save_summaries(self, summaries: List[Summary]) -> int:
        """
        批量保存 Summaries

        Args:
            summaries: Summary ORM 对象列表

        Returns:
            成功保存的数量
        """
        if not summaries:
            return 0

        with self.session() as db:
            for summary in summaries:
                db.merge(summary)
            logger.info(f"Batch saved {len(summaries)} summaries")
            return len(summaries)

    def get_summary(self, summary_id: str) -> Optional[Summary]:
        """
        根据 ID 获取 Summary

        Args:
            summary_id: 摘要 ID

        Returns:
            Summary 对象或 None
        """
        with self.session() as db:
            return db.query(Summary).filter_by(summary_id=summary_id).first()

    def get_summary_by_cluster(self, cluster_id: str) -> Optional[Summary]:
        """
        根据 Cluster ID 获取 Summary

        Args:
            cluster_id: 聚类 ID

        Returns:
            Summary 对象或 None
        """
        with self.session() as db:
            return db.query(Summary).filter_by(cluster_id=cluster_id).first()

    def get_summaries_by_week(
        self,
        week: str,
        urgency: Optional[str] = None,
        sentiment: Optional[str] = None,
    ) -> List[Summary]:
        """
        按周获取 Summaries

        Args:
            week: 周标识
            urgency: 可选的紧急程度过滤
            sentiment: 可选的情感倾向过滤

        Returns:
            Summary 列表
        """
        with self.session() as db:
            query = db.query(Summary).filter_by(week=week)

            if urgency:
                query = query.filter_by(urgency_level=urgency)
            if sentiment:
                query = query.filter_by(overall_sentiment=sentiment)

            return query.order_by(Summary.created_at.desc()).all()

    def get_urgent_summaries(
        self,
        week: str,
        min_urgency: str = UrgencyLevel.HIGH.value
    ) -> List[Summary]:
        """
        获取紧急摘要

        Args:
            week: 周标识
            min_urgency: 最小紧急程度 (high/urgent)

        Returns:
            Summary 列表
        """
        urgency_order = {
            UrgencyLevel.LOW.value: 1,
            UrgencyLevel.NORMAL.value: 2,
            UrgencyLevel.HIGH.value: 3,
            UrgencyLevel.URGENT.value: 4,
        }
        min_level = urgency_order.get(min_urgency, 3)

        with self.session() as db:
            summaries = db.query(Summary).filter_by(week=week).all()
            return [
                s for s in summaries
                if urgency_order.get(s.urgency_level, 0) >= min_level
            ]

    # ============================================
    # Report 操作
    # ============================================

    def save_report(self, report: Report) -> str:
        """
        保存 Report

        Args:
            report: Report ORM 对象

        Returns:
            保存的 report_id
        """
        with self.session() as db:
            db.merge(report)
            logger.debug(f"Saved report: {report.report_id}")
            return report.report_id

    def get_report(self, report_id: str) -> Optional[Report]:
        """
        根据 ID 获取 Report

        Args:
            report_id: 报告 ID

        Returns:
            Report 对象或 None
        """
        with self.session() as db:
            return db.query(Report).filter_by(report_id=report_id).first()

    def get_report_by_period(
        self,
        report_type: str,
        period: str
    ) -> Optional[Report]:
        """
        按周期获取 Report

        Args:
            report_type: 报告类型
            period: 周期标识

        Returns:
            Report 对象或 None
        """
        with self.session() as db:
            return db.query(Report).filter_by(
                report_type=report_type,
                period=period
            ).first()

    def get_reports(
        self,
        report_type: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[Report]:
        """
        获取 Report 列表

        Args:
            report_type: 可选的类型过滤
            status: 可选的状态过滤
            limit: 返回数量限制
            offset: 分页偏移

        Returns:
            Report 列表
        """
        with self.session() as db:
            query = db.query(Report)

            if report_type:
                query = query.filter_by(report_type=report_type)
            if status:
                query = query.filter_by(status=status)

            return query.order_by(Report.generated_at.desc()).offset(offset).limit(limit).all()

    def count_reports(
        self,
        report_type: Optional[str] = None,
        status: Optional[str] = None,
    ) -> int:
        """Count reports matching the list filter surface."""
        with self.session() as db:
            query = db.query(Report)

            if report_type:
                query = query.filter_by(report_type=report_type)
            if status:
                query = query.filter_by(status=status)

            return query.count()

    def update_report_status(
        self,
        report_id: str,
        status: str,
        error_message: Optional[str] = None,
        **kwargs
    ) -> bool:
        """
        更新 Report 状态

        Args:
            report_id: 报告 ID
            status: 新状态
            error_message: 可选的错误信息
            **kwargs: 其他要更新的字段

        Returns:
            是否更新成功
        """
        with self.session() as db:
            report = db.query(Report).filter_by(report_id=report_id).first()
            if not report:
                return False

            report.status = status
            if error_message:
                report.error_message = error_message

            for key, value in kwargs.items():
                if hasattr(report, key):
                    setattr(report, key, value)

            report.updated_at = datetime.utcnow()
            return True

    # ============================================
    # 统计和聚合查询
    # ============================================

    def get_item_stats(
        self,
        start: datetime,
        end: datetime
    ) -> Dict[str, Any]:
        """
        获取指定时间范围的 Item 统计

        Args:
            start: 开始时间
            end: 结束时间

        Returns:
            统计信息字典
        """
        with self.session() as db:
            # 总数
            total = db.query(Item).filter(
                Item.published_at >= start,
                Item.published_at <= end
            ).count()

            # 按状态统计
            status_counts = db.query(
                Item.status,
                func.count(Item.item_id)
            ).filter(
                Item.published_at >= start,
                Item.published_at <= end
            ).group_by(Item.status).all()

            # 按来源统计
            source_counts = db.query(
                Item.source,
                func.count(Item.item_id)
            ).filter(
                Item.published_at >= start,
                Item.published_at <= end
            ).group_by(Item.source).all()

            # 按分类统计
            category_counts = db.query(
                Item.category,
                func.count(Item.item_id)
            ).filter(
                Item.published_at >= start,
                Item.published_at <= end,
                Item.category.isnot(None)
            ).group_by(Item.category).all()

            return {
                "total_items": total,
                "by_status": {status: count for status, count in status_counts},
                "by_source": {source: count for source, count in source_counts},
                "by_category": {cat: count for cat, count in category_counts},
                "period_start": start.isoformat(),
                "period_end": end.isoformat(),
            }

    def get_cluster_stats(self, week: str) -> Dict[str, Any]:
        """
        获取指定周的 Cluster 统计

        Args:
            week: 周标识

        Returns:
            统计信息字典
        """
        with self.session() as db:
            total = db.query(Cluster).filter_by(week=week).count()

            # 按分类统计
            category_counts = db.query(
                Cluster.category,
                func.count(Cluster.cluster_id)
            ).filter_by(week=week).group_by(Cluster.category).all()

            # 重点聚类数量
            featured_count = db.query(Cluster).filter_by(
                week=week,
                is_featured=True
            ).count()

            return {
                "total_clusters": total,
                "featured_clusters": featured_count,
                "by_category": {cat: count for cat, count in category_counts if cat},
                "week": week,
            }

    # ============================================
    # 事务管理
    # ============================================

    def execute_in_transaction(self, operations: List[Dict[str, Any]]) -> bool:
        """
        在事务中执行多个操作

        Args:
            operations: 操作列表，每个操作是一个字典：
                {
                    "type": "insert/update/delete",
                    "table": "表名",
                    "data": {数据字典}
                }

        Returns:
            是否全部成功
        """
        with self.session() as db:
            try:
                for op in operations:
                    op_type = op.get("type")
                    table = op.get("table")
                    data = op.get("data", {})

                    if table == "items":
                        model = Item
                    elif table == "clusters":
                        model = Cluster
                    elif table == "summaries":
                        model = Summary
                    elif table == "reports":
                        model = Report
                    else:
                        continue

                    if op_type == "insert":
                        obj = model(**data)
                        db.add(obj)
                    elif op_type == "update":
                        pk_field = {
                            "items": "item_id",
                            "clusters": "cluster_id",
                            "summaries": "summary_id",
                            "reports": "report_id",
                        }.get(table)
                        pk_value = data.get(pk_field)
                        if pk_value:
                            obj = db.query(model).filter(
                                getattr(model, pk_field) == pk_value
                            ).first()
                            if obj:
                                for key, value in data.items():
                                    if hasattr(obj, key):
                                        setattr(obj, key, value)
                    elif op_type == "delete":
                        pk_field = {
                            "items": "item_id",
                            "clusters": "cluster_id",
                            "summaries": "summary_id",
                            "reports": "report_id",
                        }.get(table)
                        pk_value = data.get(pk_field)
                        if pk_value:
                            db.query(model).filter(
                                getattr(model, pk_field) == pk_value
                            ).delete()

                return True
            except SQLAlchemyError as e:
                logger.error(f"Transaction failed: {e}")
                raise StorageError(f"Transaction failed: {e}") from e

    # ============================================
    # 维护和工具方法
    # ============================================

    def vacuum(self) -> None:
        """执行 VACUUM 优化数据库"""
        with self.raw_connection() as conn:
            conn.execute("VACUUM")
            logger.info("Database vacuum completed")

    def analyze(self) -> None:
        """执行 ANALYZE 更新统计信息"""
        with self.raw_connection() as conn:
            conn.execute("ANALYZE")
            logger.info("Database analyze completed")

    def get_db_size(self) -> int:
        """
        获取数据库文件大小（字节）

        Returns:
            文件大小
        """
        return self.db_path.stat().st_size if self.db_path.exists() else 0

    def get_table_stats(self) -> Dict[str, int]:
        """
        获取各表记录数统计

        Returns:
            表名到记录数的映射
        """
        stats = {}
        with self.session() as db:
            stats["items"] = db.query(Item).count()
            stats["clusters"] = db.query(Cluster).count()
            stats["summaries"] = db.query(Summary).count()
            stats["reports"] = db.query(Report).count()
        return stats

    def close(self) -> None:
        """关闭数据库连接"""
        self.engine.dispose()
        logger.info("StorageManager connections closed")

    def __enter__(self):
        """上下文管理器入口"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.close()
        return False


# ============================================
# 工厂函数
# ============================================

def create_storage_manager(
    db_path: Optional[str] = None,
    echo: Optional[bool] = None
) -> StorageManager:
    """
    创建 StorageManager 实例

    Args:
        db_path: 数据库路径，默认为项目 data/db/intelligence.db
        echo: 是否输出 SQL 语句，默认 False
              可通过 DB_DEBUG=true 环境变量覆盖

    Returns:
        StorageManager 实例

    Security Notes:
        - 生产环境强制禁用 SQL 输出（防止信息泄露）
        - 使用 DB_DEBUG=true 环境变量启用调试模式
    """
    if db_path is None:
        env_db_path = os.getenv("INTELLIGENCE_DB_PATH")
        if env_db_path:
            db_path = env_db_path

    if db_path is None:
        # 默认路径
        base_dir = Path(__file__).parent.parent.parent
        db_path = base_dir / "data" / "db" / "intelligence.db"

    # 默认禁用 echo，除非显式启用或通过环境变量启用
    if echo is None:
        echo = os.getenv("DB_DEBUG", "false").lower() == "true"

    return StorageManager(str(db_path), echo=echo)
