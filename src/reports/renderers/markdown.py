"""
Markdown 渲染器

将报告渲染为 Markdown 格式，支持日报、周报和专题报告模板。
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from src.models.report import Report, ReportType, ReportSection, DIMENSION_TAGS


class MarkdownRenderer:
    """
    Markdown 报告渲染器

    将 Report 对象渲染为 Markdown 格式字符串。

    Examples:
        >>> renderer = MarkdownRenderer("templates")
        >>> md_content = renderer.render(report)
    """

    def __init__(self, template_dir: Optional[str] = None):
        """
        初始化渲染器

        Args:
            template_dir: 模板目录路径（可选，用于自定义模板）
        """
        self.template_dir = template_dir

    def render(self, report: Report, template_name: Optional[str] = None) -> str:
        """
        渲染报告为 Markdown

        Args:
            report: 报告实体
            template_name: 可选的自定义模板名称

        Returns:
            Markdown 格式字符串
        """
        if report.report_type == ReportType.DAILY:
            return self._render_daily(report)
        elif report.report_type == ReportType.WEEKLY:
            return self._render_weekly(report)
        elif report.report_type == ReportType.TOPIC:
            return self._render_topic(report)
        else:
            return self._render_generic(report)

    def _render_daily(self, report: Report) -> str:
        """渲染日报"""
        lines = []

        # 标题
        lines.append(f"# {report.title}")
        lines.append("")

        if report.subtitle:
            lines.append(f"> {report.subtitle}")
            lines.append("")

        # 元信息
        lines.append(f"**生成时间**: {report.generated_at.strftime('%Y-%m-%d %H:%M')}")
        lines.append("")

        # 统计概览
        stats = report.statistics
        lines.append("## 📊 今日概览")
        lines.append("")
        lines.append(f"- **情报条目**: {stats.get('total_items', 0)} 条")
        lines.append(f"- **热点话题**: {stats.get('total_clusters', 0)} 个")
        lines.append(f"- **数据来源**: {stats.get('total_sources', 0)} 个")
        lines.append(f"- **平均热度**: {stats.get('avg_heat_score', 0):.1f}")
        lines.append("")

        # 关键洞察
        overview_section = next(
            (s for s in report.sections if s.section_type == "overview"), None
        )
        if overview_section:
            key_insights = overview_section.content.get("key_insights", [])
            if key_insights:
                lines.append("### 💡 关键洞察")
                lines.append("")
                for insight in key_insights[:5]:
                    icon = "🔴" if insight.get("importance") == "high" else "🟡"
                    lines.append(f"{icon} {insight.get('content', '')}")
                lines.append("")

        # 各维度内容
        for section in report.sections:
            if section.section_type == "overview":
                continue

            lines.append(f"## {section.title}")
            lines.append("")

            items = section.content.get("items", [])
            for item in items:
                # 标题和热度
                heat_icon = "🔥" * min(int(item.get("heat_score", 0) / 20), 5)
                lines.append(f"### {item.get('title', 'Untitled')} {heat_icon}")
                lines.append("")

                # 摘要
                lines.append(item.get("summary", ""))
                lines.append("")

                # 维度标签
                dimensions = item.get("dimensions", [])
                if dimensions:
                    tags = []
                    for d in dimensions:
                        dim_tag = DIMENSION_TAGS.get(d)
                        tags.append(dim_tag.name if dim_tag else d)
                    lines.append(f"**标签**: {', '.join(tags)}")

                # 紧急程度
                urgency = item.get("urgency_level", "normal")
                if urgency != "normal":
                    urgency_map = {
                        "low": "🟢 低",
                        "high": "🟠 高",
                        "urgent": "🔴 紧急",
                    }
                    lines.append(f"**紧急程度**: {urgency_map.get(urgency, urgency)}")

                # 证据链
                evidence_items = item.get("evidence_items", [])
                if evidence_items:
                    lines.append("")
                    lines.append("**证据链**:")
                    for ev in evidence_items:
                        lines.append(f"- {ev.get('source_name')}: {ev.get('excerpt')}")

                lines.append("")
                lines.append("---")
                lines.append("")

        # 页脚
        lines.append("---")
        lines.append("")
        lines.append(
            f"*本报告由情报系统自动生成 | © {report.generated_at.year}*"
        )

        return "\n".join(lines)

    def _render_weekly(self, report: Report) -> str:
        """渲染周报"""
        lines = []

        # 标题
        lines.append(f"# {report.title}")
        lines.append("")

        if report.subtitle:
            lines.append(f"> {report.subtitle}")
            lines.append("")

        # 元信息
        date_range = f"{report.start_date.strftime('%Y-%m-%d')} ~ {report.end_date.strftime('%Y-%m-%d')}"
        lines.append(f"**报告周期**: {date_range}")
        lines.append(f"**生成时间**: {report.generated_at.strftime('%Y-%m-%d %H:%M')}")
        lines.append("")

        # 统计概览
        stats = report.statistics
        lines.append("## 📊 本周概览")
        lines.append("")
        lines.append("| 指标 | 数值 |")
        lines.append("|------|------|")
        lines.append(f"| 情报条目 | {stats.get('total_items', 0)} 条 |")
        lines.append(f"| 热点话题 | {stats.get('total_clusters', 0)} 个 |")
        lines.append(f"| 数据来源 | {stats.get('total_sources', 0)} 个 |")
        lines.append(f"| 重点报道 | {stats.get('featured_count', 0)} 个 |")
        lines.append(f"| 平均热度 | {stats.get('avg_heat_score', 0):.1f} |")
        lines.append("")

        # 来源分布
        sources = stats.get("sources", {})
        if sources:
            lines.append("### 📚 数据来源分布")
            lines.append("")
            for source, count in sorted(sources.items(), key=lambda x: x[1], reverse=True):
                lines.append(f"- **{source}**: {count} 条")
            lines.append("")

        # 维度分布
        dimensions = stats.get("dimensions", {})
        if dimensions:
            lines.append("### 🎯 维度分布")
            lines.append("")
            for dim_key, count in sorted(dimensions.items(), key=lambda x: x[1], reverse=True):
                if count > 0:
                    dim_tag = DIMENSION_TAGS.get(dim_key)
                    if dim_tag:
                        lines.append(f"- **{dim_tag.name}**: {count} 个")
            lines.append("")

        # 各章节内容
        for section in report.sections:
            if section.section_type == "overview":
                continue

            lines.append(f"## {section.title}")
            lines.append("")

            items = section.content.get("items", [])

            if section.section_type == "hot_topics":
                # 热点话题表格
                lines.append("| 排名 | 话题 | 热度 | 变化 | 维度 |")
                lines.append("|------|------|------|------|------|")
                for idx, item in enumerate(items[:10], 1):
                    title = item.get("title", "Untitled")[:30]
                    heat = item.get("heat_score", 0)
                    change = item.get("metadata", {}).get("change_marker", "-")
                    dims = item.get("dimensions", [])
                    dim_names = []
                    for d in dims[:2]:
                        dim_tag = DIMENSION_TAGS.get(d)
                        dim_names.append(dim_tag.name if dim_tag else d)
                    lines.append(f"| {idx} | {title} | {heat:.1f} | {change} | {', '.join(dim_names)} |")
                lines.append("")

            elif section.section_type == "competitor_analysis":
                # 竞品分析
                competitors = section.content.get("competitors", [])
                if competitors:
                    lines.append(f"**涉及竞品**: {', '.join(competitors)}")
                    lines.append("")

                for item in items:
                    lines.append(f"### {item.get('title', 'Untitled')}")
                    lines.append("")
                    lines.append(item.get("summary", ""))
                    lines.append("")

                    # 提及的竞品
                    mentioned = item.get("metadata", {}).get("mentioned_competitors", [])
                    if mentioned:
                        lines.append(f"🎯 **提及竞品**: {', '.join(mentioned)}")

                    # 提及的产品
                    products = item.get("metadata", {}).get("mentioned_products", [])
                    if products:
                        lines.append(f"🎮 **提及产品**: {', '.join(products)}")

                    lines.append("")

            elif section.section_type == "trending":
                # 趋势变化
                content = section.content
                lines.append(f"🆕 **新增话题**: {content.get('new_count', 0)} 个")
                lines.append(f"📈 **热度上升**: {content.get('up_count', 0)} 个")
                lines.append("")

                for item in items:
                    change = item.get("metadata", {}).get("change_marker", "")
                    change_icon = {"NEW": "🆕", "UP": "📈", "DOWN": "📉"}.get(change, "🔄")
                    lines.append(f"### {change_icon} {item.get('title', 'Untitled')}")
                    lines.append("")
                    lines.append(item.get("summary", ""))
                    lines.append("")

            else:
                # 通用渲染
                for item in items:
                    lines.append(f"### {item.get('title', 'Untitled')}")
                    lines.append("")
                    lines.append(item.get("summary", ""))
                    lines.append("")

            lines.append("")

        # 页脚
        lines.append("---")
        lines.append("")
        lines.append(
            f"*本报告由情报系统自动生成 | © {report.generated_at.year}*"
        )

        return "\n".join(lines)

    def _render_topic(self, report: Report) -> str:
        """渲染专题报告"""
        lines = []

        # 标题
        lines.append(f"# {report.title}")
        lines.append("")

        if report.subtitle:
            lines.append(f"> {report.subtitle}")
            lines.append("")

        # 元信息
        date_range = f"{report.start_date.strftime('%Y-%m-%d')} ~ {report.end_date.strftime('%Y-%m-%d')}"
        lines.append(f"**报告周期**: {date_range}")
        lines.append(f"**生成时间**: {report.generated_at.strftime('%Y-%m-%d %H:%M')}")
        lines.append("")

        # 查找专题概览章节
        topic_overview = next(
            (s for s in report.sections if s.section_type == "topic_overview"),
            None,
        )

        if topic_overview:
            content = topic_overview.content
            keywords = content.get("keywords", [])
            lines.append(f"**关键词**: {', '.join(keywords)}")
            lines.append(f"**匹配话题**: {content.get('matched_clusters', 0)} 个")
            lines.append(f"**相关条目**: {content.get('total_items', 0)} 条")
            lines.append("")

        # 深度分析
        deep_analysis = next(
            (s for s in report.sections if s.section_type == "deep_analysis"), None
        )

        if deep_analysis:
            lines.append("## 🔍 深度分析")
            lines.append("")

            items = deep_analysis.content.get("items", [])
            for idx, item in enumerate(items, 1):
                lines.append(f"### {idx}. {item.get('title', 'Untitled')}")
                lines.append("")

                # 元信息
                heat = item.get("heat_score", 0)
                urgency = item.get("urgency_level", "normal")
                lines.append(f"🔥 **热度**: {heat:.1f} | **紧急度**: {urgency}")
                lines.append("")

                # 摘要
                lines.append(item.get("summary", ""))
                lines.append("")

                # 详细信息
                metadata = item.get("metadata", {})

                # 关键词
                keywords = metadata.get("keywords", [])
                if keywords:
                    lines.append(f"🏷️ **关键词**: {', '.join(keywords[:10])}")
                    lines.append("")

                # 情感分析
                sentiment = metadata.get("sentiment", "neutral")
                sentiment_map = {
                    "positive": "😀 正面",
                    "negative": "😠 负面",
                    "neutral": "😐 中性",
                    "mixed": "🤔 混合",
                }
                lines.append(f"📊 **情感倾向**: {sentiment_map.get(sentiment, sentiment)}")

                # 提及的竞品和产品
                competitors = metadata.get("mentioned_competitors", [])
                if competitors:
                    lines.append(f"🎯 **提及竞品**: {', '.join(competitors)}")

                products = metadata.get("mentioned_products", [])
                if products:
                    lines.append(f"🎮 **提及产品**: {', '.join(products)}")

                # 证据链
                evidence_items = item.get("evidence_items", [])
                if evidence_items:
                    lines.append("")
                    lines.append("#### 📁 证据链")
                    for ev in evidence_items:
                        lines.append(f"- **{ev.get('source_name')}**: {ev.get('excerpt')}")

                lines.append("")
                lines.append("---")
                lines.append("")

        # 页脚
        lines.append("---")
        lines.append("")
        lines.append(
            f"*本报告由情报系统自动生成 | © {report.generated_at.year}*"
        )

        return "\n".join(lines)

    def _render_generic(self, report: Report) -> str:
        """通用报告渲染"""
        lines = []

        lines.append(f"# {report.title}")
        lines.append("")

        if report.subtitle:
            lines.append(f"> {report.subtitle}")
            lines.append("")

        lines.append(f"**类型**: {report.report_type.value}")
        lines.append(f"**生成时间**: {report.generated_at.strftime('%Y-%m-%d %H:%M')}")
        lines.append("")

        for section in report.sections:
            lines.append(f"## {section.title}")
            lines.append("")
            lines.append(str(section.content))
            lines.append("")

        return "\n".join(lines)
