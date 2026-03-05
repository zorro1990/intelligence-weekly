"""
数据清洗器模块

实现数据清洗功能，包括HTML标签清理、文本标准化、字段验证等。
将RawItem转换为初步清洗后的数据格式。
"""

import html
import logging
import re
from typing import Optional, Pattern

from src.models.raw_item import RawItem
from src.exceptions import DataValidationError

logger = logging.getLogger(__name__)


class DataCleaner:
    """
    数据清洗器

    负责将原始数据项(RawItem)进行清洗和标准化处理，
    包括HTML标签清理、文本标准化、字段验证等。

    Attributes:
        min_content_length: 最小内容长度要求
        max_content_length: 最大内容长度限制
        min_title_length: 最小标题长度
        max_title_length: 最大标题长度

    Examples:
        >>> cleaner = DataCleaner(min_content_length=100)
        >>> clean_result = cleaner.clean(raw_item)
        >>> if clean_result:
        ...     content_text, word_count = clean_result
    """

    # HTML标签正则表达式
    HTML_TAG_PATTERN: Pattern = re.compile(r'<[^>]+>')
    # 脚本和样式标签内容
    SCRIPT_PATTERN: Pattern = re.compile(r'<script[^>]*>.*?</script>', re.DOTALL | re.IGNORECASE)
    STYLE_PATTERN: Pattern = re.compile(r'<style[^>]*>.*?</style>', re.DOTALL | re.IGNORECASE)
    # 多余空白字符
    WHITESPACE_PATTERN: Pattern = re.compile(r'\s+')
    # 特殊字符
    SPECIAL_CHARS_PATTERN: Pattern = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]')
    # URL匹配
    URL_PATTERN: Pattern = re.compile(r'https?://\S+')
    # 邮箱匹配
    EMAIL_PATTERN: Pattern = re.compile(r'\S+@\S+\.\S+')

    def __init__(
        self,
        min_content_length: int = 100,
        max_content_length: int = 50000,
        min_title_length: int = 5,
        max_title_length: int = 500
    ):
        """
        初始化数据清洗器

        Args:
            min_content_length: 最小内容长度，低于此值视为无效
            max_content_length: 最大内容长度，超过将被截断
            min_title_length: 最小标题长度
            max_title_length: 最大标题长度
        """
        self.min_content_length = min_content_length
        self.max_content_length = max_content_length
        self.min_title_length = min_title_length
        self.max_title_length = max_title_length

        logger.info(
            f"DataCleaner initialized with min_content_length={min_content_length}, "
            f"max_content_length={max_content_length}"
        )

    def clean(self, raw_item: RawItem) -> Optional[tuple]:
        """
        清洗单个原始数据项

        执行完整的清洗流程：
        1. 验证输入数据
        2. 清理HTML标签
        3. 标准化文本
        4. 计算字数

        Args:
            raw_item: 原始数据项

        Returns:
            (content_text, word_count) 元组，清洗失败返回None

        Raises:
            DataValidationError: 数据验证失败
        """
        try:
            # 1. 验证输入数据
            self._validate_input(raw_item)

            # 2. 清洗标题
            cleaned_title = self._clean_title(raw_item.title)
            if not cleaned_title:
                logger.warning(f"Title became empty after cleaning: {raw_item.uuid}")
                return None

            # 3. 清洗内容
            content_text = self._clean_content(raw_item.content)
            if not content_text:
                content_text = cleaned_title

            # 4. 验证内容长度
            min_content_length = self._resolve_min_content_length(raw_item)
            if len(content_text) < min_content_length:
                logger.debug(
                    f"Content too short ({len(content_text)} < {min_content_length}): "
                    f"{raw_item.uuid}"
                )
                return None

            # 5. 计算字数
            word_count = self._count_words(content_text)

            logger.debug(f"Successfully cleaned item: {raw_item.uuid}, word_count={word_count}")
            return (content_text, word_count)

        except DataValidationError as e:
            logger.warning(f"Validation error for item {raw_item.uuid}: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error cleaning item {raw_item.uuid}: {e}")
            return None

    def _resolve_min_content_length(self, raw_item: RawItem) -> int:
        """
        根据内容类型解析最小内容长度阈值。

        热榜/社媒类数据常见“标题即内容”场景，统一按较低阈值放行，
        避免有效趋势信号被系统性丢弃。
        """
        content_type = getattr(raw_item.content_type, "value", str(raw_item.content_type)).lower()
        if content_type in {"news", "social"}:
            return min(self.min_content_length, max(self.min_title_length, 12))
        return self.min_content_length

    def _validate_input(self, raw_item: RawItem) -> None:
        """
        验证输入数据

        Args:
            raw_item: 原始数据项

        Raises:
            DataValidationError: 验证失败
        """
        if not raw_item.title or not raw_item.title.strip():
            raise DataValidationError("Title is empty")

        if len(raw_item.title) > self.max_title_length:
            raise DataValidationError(f"Title too long: {len(raw_item.title)} > {self.max_title_length}")

        if not raw_item.source_url:
            raise DataValidationError("Source URL is empty")

        if not raw_item.published_at:
            raise DataValidationError("Published time is missing")

    def _clean_title(self, title: str) -> str:
        """
        清洗标题

        Args:
            title: 原始标题

        Returns:
            清洗后的标题
        """
        if not title:
            return ""

        # 解码HTML实体
        cleaned = html.unescape(title)

        # 去除HTML标签
        cleaned = self.HTML_TAG_PATTERN.sub('', cleaned)

        # 标准化空白字符
        cleaned = self.WHITESPACE_PATTERN.sub(' ', cleaned)

        # 去除首尾空白
        cleaned = cleaned.strip()

        # 限制长度
        if len(cleaned) > self.max_title_length:
            cleaned = cleaned[:self.max_title_length].strip()

        return cleaned

    def _clean_content(self, content: str) -> str:
        """
        清洗内容文本

        执行以下清理操作：
        1. 移除脚本和样式标签及其内容
        2. 解码HTML实体
        3. 移除HTML标签
        4. 标准化空白字符
        5. 移除特殊控制字符

        Args:
            content: 原始内容（可能包含HTML）

        Returns:
            清洗后的纯文本
        """
        if not content:
            return ""

        text = content

        # 1. 移除脚本标签及其内容
        text = self.SCRIPT_PATTERN.sub(' ', text)

        # 2. 移除样式标签及其内容
        text = self.STYLE_PATTERN.sub(' ', text)

        # 3. 解码HTML实体
        text = html.unescape(text)

        # 4. 移除HTML标签
        text = self.HTML_TAG_PATTERN.sub(' ', text)

        # 5. 移除特殊控制字符
        text = self.SPECIAL_CHARS_PATTERN.sub('', text)

        # 6. 标准化空白字符
        text = self.WHITESPACE_PATTERN.sub(' ', text)

        # 7. 去除首尾空白
        text = text.strip()

        # 8. 限制长度
        if len(text) > self.max_content_length:
            text = text[:self.max_content_length].strip()

        return text

    def _count_words(self, text: str) -> int:
        """
        计算文本字数

        对于中文，计算字符数；
        对于英文，计算单词数。

        Args:
            text: 输入文本

        Returns:
            字数统计
        """
        if not text:
            return 0

        normalized_text = self.WHITESPACE_PATTERN.sub(' ', text).strip()

        # 中文字符计数
        chinese_chars = len(re.findall(r'[\u4e00-\u9fff]', normalized_text))

        # 英文/数字词计数
        english_words = len(re.findall(r'[a-zA-Z0-9]+', normalized_text))

        # 其他字符（标点、符号等）
        return chinese_chars + english_words

    def extract_summary(self, content_text: str, max_length: int = 200) -> str:
        """
        提取文本摘要

        取前max_length个字符作为摘要，在句子边界处截断。

        Args:
            content_text: 清洗后的文本内容
            max_length: 最大摘要长度

        Returns:
            文本摘要
        """
        if not content_text:
            return ""

        if len(content_text) <= max_length:
            return content_text

        # 尝试在句子边界截断
        truncated = content_text[:max_length]

        # 查找最后一个句子结束符
        sentence_ends = ['。', '！', '？', '.', '!', '?', '\n']
        last_end = -1

        for end_char in sentence_ends:
            pos = truncated.rfind(end_char)
            if pos > last_end:
                last_end = pos

        if last_end > max_length * 0.5:  # 如果找到合适的句子边界
            return truncated[:last_end + 1]

        # 否则在词语边界截断
        word_boundary = truncated.rfind(' ')
        if word_boundary > max_length * 0.7:
            return truncated[:word_boundary]

        return truncated + "..."

    def normalize_url(self, url: str) -> str:
        """
        标准化URL

        移除跟踪参数、标准化协议等。

        Args:
            url: 原始URL

        Returns:
            标准化后的URL
        """
        if not url:
            return ""

        # 统一使用https
        url = url.replace('http://', 'https://')

        # 移除常见的跟踪参数
        tracking_params = [
            'utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content',
            'fbclid', 'gclid', 'ttclid', 'si', 'feature'
        ]

        # 简单处理：移除?后的跟踪参数
        if '?' in url:
            base, query = url.split('?', 1)
            params = query.split('&')
            filtered_params = [
                p for p in params
                if not any(p.startswith(tp + '=') for tp in tracking_params)
            ]
            if filtered_params:
                url = base + '?' + '&'.join(filtered_params)
            else:
                url = base

        # 移除末尾的斜杠
        url = url.rstrip('/')

        return url
