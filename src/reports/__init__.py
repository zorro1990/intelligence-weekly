"""
报告生成模块

负责报告结构组装和模板渲染，支持 Markdown 和 HTML 双格式输出。
"""

from src.reports.builder import ReportBuilder
from src.reports.renderers.markdown import MarkdownRenderer
from src.reports.renderers.html import HTMLRenderer

__all__ = [
    "ReportBuilder",
    "MarkdownRenderer",
    "HTMLRenderer",
]
