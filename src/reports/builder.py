"""
报告构建器

负责组装报告结构，支持日报、周报和专题报告三种类型。
"""

import os
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from src.models.report import (
    Report,
    ReportType,
    ReportStatus,
    ReportSection,
    ReportItem,
    EvidenceItem,
    DIMENSION_TAGS,
)
from src.models.cluster import Cluster
from src.models.summary import Summary
from src.reports.renderers.markdown import MarkdownRenderer
from src.reports.renderers.html import HTMLRenderer


class ReportBuilder:
    """
    报告构建器

    组装报告结构，支持多种报告类型，并渲染为 Markdown 和 HTML 格式。

    Examples:
        >>> builder = ReportBuilder({
        ...     "template_dir": "templates",
        ...     "output_dir": "output",
        ...     "company_name": "游戏公司"
        ... })
        >>> report = builder.build(
        ...     report_type=ReportType.WEEKLY,
        ...     start_date=datetime.now() - timedelta(days=7),
        ...     end_date=datetime.now(),
        ...     clusters=[cluster1, cluster2],
        ...     summaries=[summary1, summary2]
        ... )
    """

    def __init__(self, config: Dict[str, Any]):
        """
        初始化报告构建器

        Args:
            config: 配置字典，包含 template_dir, output_dir, company_name 等
        """
        self.config = config
        self.template_dir = config.get("template_dir", "src/reports/templates")
        self.output_dir = config.get("output_dir", "output/reports")
        self.company_name = config.get("company_name", "游戏公司")
        self.max_items_per_section = config.get("max_items_per_section", 10)

        # 初始化渲染器
        self.markdown_renderer = MarkdownRenderer(self.template_dir)
        self.html_renderer = HTMLRenderer(self.template_dir)

    def build(
        self,
        report_type: ReportType,
        start_date: datetime,
        end_date: datetime,
        clusters: List[Cluster],
        summaries: List[Summary],
        title: Optional[str] = None,
        subtitle: Optional[str] = None,
        filter_keywords: Optional[List[str]] = None,
    ) -> Report:
        """
        构建报告

        Args:
            report_type: 报告类型 (daily/weekly/topic)
            start_date: 报告覆盖开始时间
            end_date: 报告覆盖结束时间
            clusters: 聚类列表
            summaries: 摘要列表
            title: 自定义标题，None则自动生成
            subtitle: 副标题
            filter_keywords: 专题报告的关键词过滤

        Returns:
            Report: 报告实体
        """
        # 创建报告基础结构
        report = Report(
            id=str(uuid4()),
            report_type=report_type,
            start_date=start_date,
            end_date=end_date,
            title=title or self._generate_title(report_type, start_date, end_date),
            subtitle=subtitle,
            status=ReportStatus.GENERATING,
            config_snapshot=self.config,
        )

        # 构建统计信息
        report.statistics = self._build_statistics(clusters, summaries)

        # 根据报告类型构建章节
        if report_type == ReportType.DAILY:
            report.sections = self._build_daily_sections(clusters, summaries)
        elif report_type == ReportType.WEEKLY:
            report.sections = self._build_weekly_sections(clusters, summaries)
        elif report_type == ReportType.TOPIC:
            report.sections = self._build_topic_sections(
                clusters, summaries, filter_keywords or []
            )

        # 标记重点聚类
        report.featured_clusters = self._select_featured_clusters(clusters)

        # 更新状态
        report.status = ReportStatus.COMPLETED

        return report

    def _generate_title(
        self, report_type: ReportType, start_date: datetime, end_date: datetime
    ) -> str:
        """生成报告标题"""
        date_str = start_date.strftime("%Y年%m月%d日")

        if report_type == ReportType.DAILY:
            return f"{self.company_name}情报日报 - {date_str}"
        elif report_type == ReportType.WEEKLY:
            week_str = start_date.strftime("%Y年第%W周")
            return f"{self.company_name}情报周报 - {week_str}"
        elif report_type == ReportType.TOPIC:
            return f"{self.company_name}专题情报报告 - {date_str}"
        else:
            return f"{self.company_name}情报报告"

    def _build_statistics(
        self, clusters: List[Cluster], summaries: List[Summary]
    ) -> Dict[str, Any]:
        """构建统计信息"""
        # 计算来源分布
        source_dist: Dict[str, int] = {}
        for cluster in clusters:
            for source, count in cluster.source_distribution.items():
                source_dist[source] = source_dist.get(source, 0) + count

        # 计算维度分布
        dimension_dist = {
            "competitor": 0,
            "technology": 0,
            "policy": 0,
            "market": 0,
            "sentiment": 0,
        }
        for summary in summaries:
            if summary.topic_category in dimension_dist:
                dimension_dist[summary.topic_category] += 1

        # 计算情感分布
        sentiment_dist = {"positive": 0, "negative": 0, "neutral": 0, "mixed": 0}
        for summary in summaries:
            sentiment_dist[summary.overall_sentiment] += 1

        return {
            "total_clusters": len(clusters),
            "total_items": sum(c.item_count for c in clusters),
            "total_sources": len(source_dist),
            "sources": source_dist,
            "dimensions": dimension_dist,
            "sentiments": sentiment_dist,
            "avg_heat_score": sum(c.heat_score for c in clusters) / len(clusters)
            if clusters
            else 0,
            "featured_count": sum(1 for c in clusters if c.is_featured),
        }

    def _build_daily_sections(
        self, clusters: List[Cluster], summaries: List[Summary]
    ) -> List[ReportSection]:
        """构建日报章节"""
        sections = []

        # 1. 概览章节
        sections.append(
            ReportSection(
                title="今日概览",
                section_type="overview",
                content=self._build_overview_content(clusters, summaries),
                order=1,
            )
        )

        # 2. 按维度分类的热点
        summary_map = {s.cluster_id: s for s in summaries}

        for dim_key, dim_tag in DIMENSION_TAGS.items():
            dim_clusters = [
                c
                for c in clusters
                if c.id in summary_map
                and summary_map[c.id].topic_category == dim_key
            ]

            if dim_clusters:
                # 按热度排序
                dim_clusters.sort(key=lambda x: x.heat_score, reverse=True)

                items = self._build_report_items(
                    dim_clusters[:5], summary_map, dim_key
                )

                sections.append(
                    ReportSection(
                        title=dim_tag.name,
                        section_type=f"dimension_{dim_key}",
                        content={
                            "items": [item.model_dump() for item in items],
                            "dimension": dim_tag.model_dump(),
                            "count": len(dim_clusters),
                        },
                        order=len(sections) + 1,
                    )
                )

        return sections

    def _build_weekly_sections(
        self, clusters: List[Cluster], summaries: List[Summary]
    ) -> List[ReportSection]:
        """构建周报章节"""
        sections = []
        summary_map = {s.cluster_id: s for s in summaries}

        # 1. 概览章节
        sections.append(
            ReportSection(
                title="本周概览",
                section_type="overview",
                content=self._build_overview_content(clusters, summaries),
                order=1,
            )
        )

        # 2. 热点话题排行
        sorted_clusters = sorted(clusters, key=lambda x: x.heat_score, reverse=True)
        hot_topics = self._build_report_items(
            sorted_clusters[: self.max_items_per_section], summary_map
        )

        sections.append(
            ReportSection(
                title="热点话题 TOP10",
                section_type="hot_topics",
                content={
                    "items": [item.model_dump() for item in hot_topics],
                    "chart_data": self._build_heat_chart_data(sorted_clusters[:10]),
                },
                order=2,
            )
        )

        # 3. 竞品分析
        competitor_clusters = [
            c
            for c in clusters
            if c.id in summary_map
            and summary_map[c.id].mentioned_competitors
        ]

        if competitor_clusters:
            competitor_items = self._build_report_items(
                competitor_clusters[:5], summary_map, "competitor"
            )
            sections.append(
                ReportSection(
                    title="竞品动态",
                    section_type="competitor_analysis",
                    content={
                        "items": [item.model_dump() for item in competitor_items],
                        "competitors": self._extract_all_competitors(summaries),
                    },
                    order=3,
                )
            )

        # 4. 趋势变化
        trending_clusters = [
            c for c in clusters if c.change_marker in ("NEW", "UP", "DELTA")
        ]
        if trending_clusters:
            trending_items = self._build_report_items(
                sorted(trending_clusters, key=lambda x: x.heat_score, reverse=True)[:5],
                summary_map,
            )
            sections.append(
                ReportSection(
                    title="趋势变化",
                    section_type="trending",
                    content={
                        "items": [item.model_dump() for item in trending_items],
                        "new_count": sum(1 for c in trending_clusters if c.change_marker == "NEW"),
                        "up_count": sum(1 for c in trending_clusters if c.change_marker == "UP"),
                    },
                    order=4,
                )
            )

        return sections

    def _build_topic_sections(
        self,
        clusters: List[Cluster],
        summaries: List[Summary],
        keywords: List[str],
    ) -> List[ReportSection]:
        """构建专题报告章节"""
        sections = []
        summary_map = {s.cluster_id: s for s in summaries}

        # 过滤相关聚类
        filtered_clusters = []
        for cluster in clusters:
            summary = summary_map.get(cluster.id)
            if not summary:
                continue

            # 检查关键词匹配
            text_to_search = f"{cluster.representative_title} {' '.join(cluster.topic_keywords)} {summary.short_summary}"
            text_to_search = text_to_search.lower()

            if any(kw.lower() in text_to_search for kw in keywords):
                filtered_clusters.append(cluster)

        # 1. 专题概览
        sections.append(
            ReportSection(
                title=f"专题分析: {', '.join(keywords)}",
                section_type="topic_overview",
                content={
                    "keywords": keywords,
                    "matched_clusters": len(filtered_clusters),
                    "total_items": sum(c.item_count for c in filtered_clusters),
                    "time_range": {
                        "start": min(c.start_time for c in filtered_clusters).isoformat()
                        if filtered_clusters
                        else None,
                        "end": max(c.end_time for c in filtered_clusters).isoformat()
                        if filtered_clusters
                        else None,
                    },
                },
                order=1,
            )
        )

        # 2. 深度分析
        if filtered_clusters:
            sorted_clusters = sorted(
                filtered_clusters, key=lambda x: x.heat_score, reverse=True
            )
            topic_items = self._build_report_items(
                sorted_clusters[: self.max_items_per_section], summary_map
            )

            sections.append(
                ReportSection(
                    title="深度分析",
                    section_type="deep_analysis",
                    content={
                        "items": [item.model_dump() for item in topic_items],
                        "keywords": keywords,
                    },
                    order=2,
                )
            )

        return sections

    def _build_overview_content(
        self, clusters: List[Cluster], summaries: List[Summary]
    ) -> Dict[str, Any]:
        """构建概览内容"""
        summary_map = {s.cluster_id: s for s in summaries}

        # 提取关键洞察
        all_insights = []
        for summary in summaries:
            all_insights.extend(summary.insights[:3])  # 每个摘要取前3个洞察

        # 按重要程度排序
        importance_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        def _insight_importance(insight: Any) -> str:
            if isinstance(insight, dict):
                return insight.get("importance", "medium")
            return getattr(insight, "importance", "medium")

        all_insights.sort(
            key=lambda x: importance_order.get(_insight_importance(x), 2)
        )

        serialized_insights = [
            insight.model_dump() if hasattr(insight, "model_dump") else insight
            for insight in all_insights[:5]
        ]

        return {
            "statistics": {
                "total_clusters": len(clusters),
                "total_items": sum(c.item_count for c in clusters),
                "avg_heat_score": round(
                    sum(c.heat_score for c in clusters) / len(clusters), 2
                )
                if clusters
                else 0,
            },
            "key_insights": serialized_insights,  # 取前5个关键洞察
            "top_dimensions": self._get_top_dimensions(summaries),
        }

    def _build_report_items(
        self,
        clusters: List[Cluster],
        summary_map: Dict[str, Summary],
        default_dimension: Optional[str] = None,
    ) -> List[ReportItem]:
        """构建报告条目列表"""
        items = []

        for cluster in clusters:
            summary = summary_map.get(cluster.id)
            if not summary:
                continue

            # 确定维度标签
            dimensions = []
            if summary.topic_category:
                dimensions.append(summary.topic_category)
            elif default_dimension:
                dimensions.append(default_dimension)

            # 构建证据链
            evidence_items = [
                EvidenceItem(
                    title=f"来源: {source}",
                    source_name=source,
                    source_url="",  # 需要从原始items获取
                    published_at=cluster.start_time,
                    excerpt=f"共{count}条相关报道",
                    relevance_score=1.0,
                )
                for source, count in cluster.source_distribution.items()
            ]

            item = ReportItem(
                cluster_id=cluster.id,
                title=cluster.representative_title,
                summary=summary.short_summary,
                dimensions=dimensions,
                urgency_level=summary.urgency_level,
                heat_score=cluster.heat_score,
                evidence_items=evidence_items,
                metadata={
                    "change_marker": cluster.change_marker,
                    "heat_change_ratio": cluster.heat_change_ratio,
                    "keywords": cluster.topic_keywords,
                    "sentiment": summary.overall_sentiment,
                    "mentioned_competitors": summary.mentioned_competitors,
                    "mentioned_products": summary.mentioned_products,
                },
            )
            items.append(item)

        return items

    def _build_heat_chart_data(self, clusters: List[Cluster]) -> List[Dict[str, Any]]:
        """构建热度图表数据"""
        return [
            {
                "label": c.representative_title[:20] + "..."
                if len(c.representative_title) > 20
                else c.representative_title,
                "value": round(c.heat_score, 2),
                "change_marker": c.change_marker,
            }
            for c in clusters
        ]

    def _extract_all_competitors(self, summaries: List[Summary]) -> List[str]:
        """提取所有提及的竞品"""
        competitors = set()
        for summary in summaries:
            competitors.update(summary.mentioned_competitors)
        return sorted(list(competitors))

    def _get_top_dimensions(self, summaries: List[Summary], top_n: int = 3) -> List[str]:
        """获取主要维度"""
        dim_count: Dict[str, int] = {}
        for summary in summaries:
            if summary.topic_category:
                dim_count[summary.topic_category] = (
                    dim_count.get(summary.topic_category, 0) + 1
                )

        sorted_dims = sorted(dim_count.items(), key=lambda x: x[1], reverse=True)
        return [dim for dim, _ in sorted_dims[:top_n]]

    def _select_featured_clusters(self, clusters: List[Cluster]) -> List[str]:
        """选择重点聚类"""
        # 选择热度最高的前5个
        sorted_clusters = sorted(clusters, key=lambda x: x.heat_score, reverse=True)
        return [c.id for c in sorted_clusters[:5]]

    def render_markdown(
        self, report: Report, template_name: Optional[str] = None
    ) -> str:
        """
        渲染 Markdown 格式报告

        Args:
            report: 报告实体
            template_name: 可选的自定义模板名称

        Returns:
            Markdown 格式字符串
        """
        return self.markdown_renderer.render(report, template_name)

    def render_html(self, report: Report, template_name: Optional[str] = None) -> str:
        """
        渲染 HTML 格式报告

        Args:
            report: 报告实体
            template_name: 可选的自定义模板名称

        Returns:
            HTML 格式字符串
        """
        return self.html_renderer.render(report, template_name)

    def save_report(
        self, report: Report, formats: List[str] = None
    ) -> Dict[str, str]:
        """
        保存报告到文件

        Args:
            report: 报告实体
            formats: 输出格式列表，默认 ["markdown", "html"]

        Returns:
            文件路径字典 {format: path}
        """
        if formats is None:
            formats = ["markdown", "html"]

        # 构建输出路径
        date_dir = report.generated_at.strftime("%Y/%m")
        output_dir = os.path.join(self.output_dir, date_dir)
        os.makedirs(output_dir, exist_ok=True)

        file_prefix = report.generated_at.strftime("%Y-%m-%d")
        if report.report_type == ReportType.WEEKLY:
            file_prefix += f"_W{report.start_date.strftime('%W')}"
        file_prefix += f"_{report.report_type.value}"

        paths = {}

        if "markdown" in formats:
            md_content = self.render_markdown(report)
            md_path = os.path.join(output_dir, f"{file_prefix}.md")
            with open(md_path, "w", encoding="utf-8") as f:
                f.write(md_content)
            report.markdown_path = md_path
            paths["markdown"] = md_path

        if "html" in formats:
            html_content = self.render_html(report)
            html_path = os.path.join(output_dir, f"{file_prefix}.html")
            with open(html_path, "w", encoding="utf-8") as f:
                f.write(html_content)
            report.html_path = html_path
            paths["html"] = html_path

        return paths
