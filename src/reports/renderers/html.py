"""
HTML 渲染器

将报告渲染为 HTML 格式，使用 Jinja2 模板引擎，支持深色主题。
"""

import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape

from src.models.report import Report, ReportType, DIMENSION_TAGS


class HTMLRenderer:
    """
    HTML 报告渲染器

    将 Report 对象渲染为 HTML 格式字符串，支持深色主题和响应式设计。

    Examples:
        >>> renderer = HTMLRenderer("templates")
        >>> html_content = renderer.render(report)
    """

    def __init__(self, template_dir: Optional[str] = None):
        """
        初始化渲染器

        Args:
            template_dir: 模板目录路径，默认使用内置模板
        """
        self.template_dir = template_dir or os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "templates"
        )

        # 初始化 Jinja2 环境
        self.env = Environment(
            loader=FileSystemLoader(self.template_dir),
            autoescape=select_autoescape(["html", "xml"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )

        # 添加自定义过滤器
        self.env.filters["format_date"] = self._format_date
        self.env.filters["format_datetime"] = self._format_datetime
        self.env.filters["heat_stars"] = self._heat_stars
        self.env.filters["urgency_badge"] = self._urgency_badge
        self.env.filters["sentiment_icon"] = self._sentiment_icon
        self.env.globals["min"] = min
        self.env.globals["max"] = max

    def render(self, report: Report, template_name: Optional[str] = None) -> str:
        """
        渲染报告为 HTML

        Args:
            report: 报告实体
            template_name: 可选的自定义模板名称

        Returns:
            HTML 格式字符串
        """
        # 选择模板
        if template_name:
            template = self.env.get_template(template_name)
        else:
            template_map = {
                ReportType.DAILY: "daily.html",
                ReportType.WEEKLY: "weekly.html",
                ReportType.TOPIC: "daily.html",  # 专题使用日报模板变体
            }
            template_file = template_map.get(report.report_type, "daily.html")

            try:
                template = self.env.get_template(template_file)
            except Exception:
                # 如果模板不存在，使用基础模板
                template = None

        if template:
            return template.render(
                report=report,
                dimension_tags=DIMENSION_TAGS,
                generation_time=datetime.now(),
            )
        else:
            # 使用内置渲染逻辑
            return self._render_builtin(report)

    def _render_builtin(self, report: Report) -> str:
        """使用内置模板渲染"""
        # 读取基础模板
        base_template = self._get_base_template()

        # 生成内容
        if report.report_type == ReportType.DAILY:
            content = self._render_daily_content(report)
        elif report.report_type == ReportType.WEEKLY:
            content = self._render_weekly_content(report)
        elif report.report_type == ReportType.TOPIC:
            content = self._render_topic_content(report)
        else:
            content = self._render_generic_content(report)

        # 替换占位符
        html = base_template.replace("{{ content }}", content)
        html = html.replace("{{ title }}", report.title)
        html = html.replace(
            "{{ subtitle }}", report.subtitle or ""
        )
        html = html.replace(
            "{{ generation_time }}", report.generated_at.strftime("%Y-%m-%d %H:%M")
        )

        # 插入统计面板
        stats_html = self._render_statistics_panel(report)
        html = html.replace("{{ statistics_panel }}", stats_html)

        # 插入图表脚本
        chart_script = self._render_chart_script(report)
        html = html.replace("{{ chart_script }}", chart_script)

        return html

    def _render_daily_content(self, report: Report) -> str:
        """渲染日报内容"""
        lines = ['<div class="report-content"\u003e']

        for section in report.sections:
            if section.section_type == "overview":
                continue

            lines.append(f'<section class="report-section"\u003e')
            lines.append(f'<h2 class="section-title"\u003e{section.title}</h2\u003e')

            items = section.content.get("items", [])
            for item in items:
                lines.append('<div class="content-card"\u003e')

                # 标题栏
                heat_score = item.get("heat_score", 0)
                heat_width = min(heat_score, 100)

                lines.append('<div class="card-header"\u003e')
                lines.append(f'<h3 class="card-title"\u003e{item.get("title", "Untitled")}</h3\u003e')
                lines.append(
                    f'<div class="heat-indicator"\u003e'
                    f'<div class="heat-bar" style="width: {heat_width}%"></div\u003e'
                    f'<span class="heat-score">{heat_score:.1f}</span\u003e'
                    f'</div\u003e'
                )
                lines.append('</div\u003e')

                # 摘要
                lines.append(f'<p class="card-summary">{item.get("summary", "")}</p\u003e')

                # 标签
                dimensions = item.get("dimensions", [])
                if dimensions:
                    lines.append('<div class="card-tags"\u003e')
                    for dim in dimensions:
                        tag = DIMENSION_TAGS.get(dim)
                        if tag:
                            lines.append(
                                f'<span class="tag" style="'
                                f'color: {tag.color}; '
                                f'background: {tag.bg_color};"\u003e'
                                f'{tag.name}</span\u003e'
                            )

                    # 紧急程度
                    urgency = item.get("urgency_level", "normal")
                    if urgency != "normal":
                        urgency_class = f"urgency-{urgency}"
                        urgency_text = {"high": "高", "urgent": "紧急", "low": "低"}.get(
                            urgency, urgency
                        )
                        lines.append(
                            f'<span class="tag urgency-badge {urgency_class}">'
                            f'{urgency_text}</span\u003e'
                        )

                    lines.append('</div\u003e')

                # 证据链
                evidence_items = item.get("evidence_items", [])
                if evidence_items:
                    lines.append('<div class="evidence-chain"\u003e')
                    lines.append('<button class="evidence-toggle" onclick="toggleEvidence(this)"\u003e')
                    lines.append(f'📁 查看证据链 ({len(evidence_items)} 条)')
                    lines.append('</button\u003e')
                    lines.append('<div class="evidence-list" style="display: none;"\u003e')

                    for ev in evidence_items:
                        lines.append('<div class="evidence-item"\u003e')
                        lines.append(f'<div class="evidence-source">{ev.get("source_name", "")}</div\u003e')
                        lines.append(f'<div class="evidence-excerpt">{ev.get("excerpt", "")}</div\u003e')
                        lines.append('</div\u003e')

                    lines.append('</div\u003e')
                    lines.append('</div\u003e')

                lines.append('</div\u003e')  # end card

            lines.append('</section\u003e')

        lines.append('</div\u003e')
        return "\n".join(lines)

    def _render_weekly_content(self, report: Report) -> str:
        """渲染周报内容"""
        lines = ['<div class="report-content"\u003e']

        for section in report.sections:
            if section.section_type == "overview":
                continue

            lines.append(f'<section class="report-section"\u003e')
            lines.append(f'<h2 class="section-title"\u003e{section.title}</h2\u003e')

            items = section.content.get("items", [])

            if section.section_type == "hot_topics":
                # 热点话题排行
                lines.append('<div class="topics-table-container"\u003e')
                lines.append('<table class="topics-table"\u003e')
                lines.append('<thead\u003e')
                lines.append('<tr\u003e<th>排名</th><th>话题</th><th>热度</th><th>变化</th><th>维度</th></tr>')
                lines.append('</thead\u003e')
                lines.append('<tbody\u003e')

                for idx, item in enumerate(items[:10], 1):
                    title = item.get("title", "Untitled")
                    heat = item.get("heat_score", 0)
                    change = item.get("metadata", {}).get("change_marker", "-")
                    dims = item.get("dimensions", [])

                    change_icon = {"NEW": "🆕", "UP": "📈", "DOWN": "📉"}.get(
                        change, "-"
                    )

                    dim_names = []
                    for d in dims[:2]:
                        dim_tag = DIMENSION_TAGS.get(d)
                        dim_names.append(dim_tag.name if dim_tag else d)

                    lines.append('<tr\u003e')
                    lines.append(f'<td class="rank">{idx}</td>')
                    lines.append(f'<td class="topic-title">{title}</td>')
                    lines.append(f'<td class="heat">{heat:.1f}</td>')
                    lines.append(f'<td class="change">{change_icon} {change}</td>')
                    lines.append(f'<td class="dims">{", ".join(dim_names)}</td>')
                    lines.append('</tr\u003e')

                lines.append('</tbody\u003e')
                lines.append('</table\u003e')
                lines.append('</div\u003e')

                # 详细卡片
                lines.append('<div class="cards-grid"\u003e')
                for item in items[:5]:
                    lines.append('<div class="content-card featured"\u003e')
                    lines.append(f'<h3>{item.get("title", "Untitled")}</h3>')
                    lines.append(f'<p>{item.get("summary", "")}</p\u003e')
                    lines.append('</div\u003e')
                lines.append('</div\u003e')

            else:
                # 通用渲染
                for item in items:
                    lines.append('<div class="content-card"\u003e')
                    lines.append(f'<h3>{item.get("title", "Untitled")}</h3>')
                    lines.append(f'<p>{item.get("summary", "")}</p\u003e')
                    lines.append('</div\u003e')

            lines.append('</section\u003e')

        lines.append('</div\u003e')
        return "\n".join(lines)

    def _render_topic_content(self, report: Report) -> str:
        """渲染专题内容"""
        lines = ['<div class="report-content"\u003e']

        # 专题概览
        topic_overview = next(
            (s for s in report.sections if s.section_type == "topic_overview"),
            None,
        )

        if topic_overview:
            content = topic_overview.content
            keywords = content.get("keywords", [])

            lines.append('<section class="topic-overview"\u003e')
            lines.append('<div class="keywords-cloud"\u003e')
            for kw in keywords:
                lines.append(f'<span class="keyword-tag">{kw}</span\u003e')
            lines.append('</div\u003e')
            lines.append('</section\u003e')

        # 深度分析
        deep_analysis = next(
            (s for s in report.sections if s.section_type == "deep_analysis"), None
        )

        if deep_analysis:
            lines.append('<section class="deep-analysis"\u003e')
            lines.append('<h2 class="section-title">深度分析</h2\u003e')

            items = deep_analysis.content.get("items", [])
            for idx, item in enumerate(items, 1):
                lines.append('<div class="content-card detailed"\u003e')

                # 标题和序号
                lines.append(f'<div class="card-number">{idx:02d}</div\u003e')
                lines.append('<div class="card-body"\u003e')
                lines.append(f'<h3>{item.get("title", "Untitled")}</h3\u003e')

                # 元信息
                heat = item.get("heat_score", 0)
                urgency = item.get("urgency_level", "normal")
                metadata = item.get("metadata", {})
                sentiment = metadata.get("sentiment", "neutral")

                lines.append('<div class="card-meta"\u003e')
                lines.append(f'<span class="meta-item">🔥 热度: {heat:.1f}</span\u003e')
                lines.append(f'<span class="meta-item">紧急度: {urgency}</span\u003e')
                lines.append(f'<span class="meta-item">情感: {sentiment}</span\u003e')
                lines.append('</div\u003e')

                # 摘要
                lines.append(f'<p class="card-summary">{item.get("summary", "")}</p\u003e')

                # 关键词
                keywords = metadata.get("keywords", [])
                if keywords:
                    lines.append('<div class="card-keywords"\u003e')
                    for kw in keywords[:10]:
                        lines.append(f'<span class="kw-tag">{kw}</span\u003e')
                    lines.append('</div\u003e')

                # 提及的竞品和产品
                competitors = metadata.get("mentioned_competitors", [])
                products = metadata.get("mentioned_products", [])

                if competitors or products:
                    lines.append('<div class="mentions"\u003e')
                    if competitors:
                        lines.append(f'<div>🎯 竞品: {", ".join(competitors)}</div>')
                    if products:
                        lines.append(f'<div>🎮 产品: {", ".join(products)}</div>')
                    lines.append('</div\u003e')

                # 证据链
                evidence_items = item.get("evidence_items", [])
                if evidence_items:
                    lines.append('<div class="evidence-chain"\u003e')
                    lines.append('<button class="evidence-toggle" onclick="toggleEvidence(this)"\u003e')
                    lines.append(f'📁 查看证据链 ({len(evidence_items)} 条)')
                    lines.append('</button\u003e')
                    lines.append('<div class="evidence-list" style="display: none;"\u003e')

                    for ev in evidence_items:
                        lines.append('<div class="evidence-item"\u003e')
                        lines.append(f'<div class="evidence-source">{ev.get("source_name", "")}</div\u003e')
                        lines.append(f'<div class="evidence-excerpt">{ev.get("excerpt", "")}</div>')
                        lines.append('</div\u003e')

                    lines.append('</div\u003e')
                    lines.append('</div\u003e')

                lines.append('</div\u003e')  # end card-body
                lines.append('</div\u003e')  # end card

            lines.append('</section\u003e')

        lines.append('</div\u003e')
        return "\n".join(lines)

    def _render_generic_content(self, report: Report) -> str:
        """渲染通用内容"""
        lines = ['<div class="report-content"\u003e']

        for section in report.sections:
            lines.append(f'<section class="report-section"\u003e')
            lines.append(f'<h2 class="section-title">{section.title}</h2\u003e')
            lines.append(f'<pre>{section.content}</pre>')
            lines.append('</section\u003e')

        lines.append('</div\u003e')
        return "\n".join(lines)

    def _render_statistics_panel(self, report: Report) -> str:
        """渲染统计面板"""
        stats = report.statistics

        html = f"""
        <div class="stats-panel">
            <div class="stat-card">
                <div class="stat-value">{stats.get('total_clusters', 0)}</div>
                <div class="stat-label">热点话题</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{stats.get('total_items', 0)}</div>
                <div class="stat-label">情报条目</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{stats.get('total_sources', 0)}</div>
                <div class="stat-label">数据来源</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{stats.get('avg_heat_score', 0):.1f}</div>
                <div class="stat-label">平均热度</div>
            </div>
        </div>
        """
        return html

    def _render_chart_script(self, report: Report) -> str:
        """渲染图表脚本"""
        stats = report.statistics

        # 维度分布数据
        dimensions = stats.get("dimensions", {})
        dim_labels = []
        dim_data = []
        dim_colors = []

        for dim_key, count in dimensions.items():
            if count > 0:
                tag = DIMENSION_TAGS.get(dim_key)
                if tag:
                    dim_labels.append(tag.name)
                    dim_data.append(count)
                    dim_colors.append(tag.color)

        # 情感分布数据
        sentiments = stats.get("sentiments", {})
        sent_labels = ["正面", "负面", "中性", "混合"]
        sent_data = [
            sentiments.get("positive", 0),
            sentiments.get("negative", 0),
            sentiments.get("neutral", 0),
            sentiments.get("mixed", 0),
        ]
        sent_colors = ["#22c55e", "#ef4444", "#6b7280", "#a855f7"]

        script = f"""
        <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
        <script>
        // 维度分布图表
        const dimCtx = document.getElementById('dimensionChart')?.getContext('2d');
        if (dimCtx) {{
            new Chart(dimCtx, {{
                type: 'doughnut',
                data: {{
                    labels: {dim_labels},
                    datasets: [{{
                        data: {dim_data},
                        backgroundColor: {dim_colors},
                        borderWidth: 0
                    }}]
                }},
                options: {{
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {{
                        legend: {{
                            position: 'right',
                            labels: {{ color: '#e5e7eb' }}
                        }}
                    }}
                }}
            }});
        }}

        // 情感分布图表
        const sentCtx = document.getElementById('sentimentChart')?.getContext('2d');
        if (sentCtx) {{
            new Chart(sentCtx, {{
                type: 'bar',
                data: {{
                    labels: {sent_labels},
                    datasets: [{{
                        label: '数量',
                        data: {sent_data},
                        backgroundColor: {sent_colors},
                        borderRadius: 4
                    }}]
                }},
                options: {{
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {{
                        legend: {{ display: false }}
                    }},
                    scales: {{
                        y: {{
                            beginAtZero: true,
                            ticks: {{ color: '#9ca3af' }},
                            grid: {{ color: '#374151' }}
                        }},
                        x: {{
                            ticks: {{ color: '#9ca3af' }},
                            grid: {{ display: false }}
                        }}
                    }}
                }}
            }});
        }}

        // 证据链折叠/展开
        function toggleEvidence(btn) {{
            const list = btn.nextElementSibling;
            if (list.style.display === 'none') {{
                list.style.display = 'block';
                btn.textContent = btn.textContent.replace('📁', '📂');
            }} else {{
                list.style.display = 'none';
                btn.textContent = btn.textContent.replace('📂', '📁');
            }}
        }}
        </script>
        """
        return script

    def _get_base_template(self) -> str:
        """获取基础 HTML 模板"""
        template_path = os.path.join(self.template_dir, "base.html")
        if os.path.exists(template_path):
            with open(template_path, "r", encoding="utf-8") as f:
                return f.read()

        # 返回默认模板
        return self._get_default_base_template()

    def _get_default_base_template(self) -> str:
        """获取默认基础模板"""
        return """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ title }}</title>
    <link rel="stylesheet" href="../assets/style.css">
</head>
<body>
    <div class="report-container">
        <header class="report-header">
            <h1 class="report-title">{{ title }}</h1>
            <p class="report-subtitle">{{ subtitle }}</p>
            <div class="report-meta">
                <span>生成时间: {{ generation_time }}</span>
            </div>
        </header>

        {{ statistics_panel }}

        <div class="charts-row">
            <div class="chart-container">
                <canvas id="dimensionChart"></canvas>
            </div>
            <div class="chart-container">
                <canvas id="sentimentChart"></canvas>
            </div>
        </div>

        {{ content }}

        <footer class="report-footer">
            <p>本报告由情报系统自动生成</p>
        </footer>
    </div>

    {{ chart_script }}
</body>
</html>
"""

    # 过滤器方法
    def _format_date(self, value: datetime) -> str:
        """格式化日期"""
        return value.strftime("%Y-%m-%d")

    def _format_datetime(self, value: datetime) -> str:
        """格式化日期时间"""
        return value.strftime("%Y-%m-%d %H:%M")

    def _heat_stars(self, value: float) -> str:
        """热度转星星"""
        count = min(int(value / 20), 5)
        return "🔥" * count + "⚪" * (5 - count)

    def _urgency_badge(self, value: str) -> str:
        """紧急程度转标签"""
        mapping = {
            "low": '<span class="badge badge-low">低</span>',
            "normal": '<span class="badge badge-normal">普通</span>',
            "high": '<span class="badge badge-high">高</span>',
            "urgent": '<span class="badge badge-urgent">紧急</span>',
        }
        return mapping.get(value, value)

    def _sentiment_icon(self, value: str) -> str:
        """情感转图标"""
        mapping = {
            "positive": "😀",
            "negative": "😠",
            "neutral": "😐",
            "mixed": "🤔",
        }
        return mapping.get(value, "😐")
