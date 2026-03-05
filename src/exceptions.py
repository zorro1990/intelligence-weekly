"""
自定义异常模块

定义情报周报系统中使用的所有自定义异常。
"""


class IntelligenceReportError(Exception):
    """情报周报系统基础异常"""
    pass


class SourceConnectionError(IntelligenceReportError):
    """数据源连接错误"""
    pass


class DataValidationError(IntelligenceReportError):
    """数据验证错误"""
    pass


class ClusteringError(IntelligenceReportError):
    """聚类错误"""
    pass


class LLMError(IntelligenceReportError):
    """LLM 调用错误"""
    pass


class ReportGenerationError(IntelligenceReportError):
    """报告生成错误"""
    pass


class StorageError(IntelligenceReportError):
    """存储错误"""
    pass


class ConfigurationError(IntelligenceReportError):
    """配置错误"""
    pass
