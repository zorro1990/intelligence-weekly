"""
Prompt 管理模块

管理Prompt模板的加载、变量替换和游戏行业上下文注入。
"""

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from string import Template


class PromptManager:
    """
    Prompt 管理器

    负责加载Prompt模板、变量替换和游戏行业上下文注入。

    Examples:
        >>> pm = PromptManager("/path/to/prompts")
        >>> prompt = pm.load_template("weekly_topic")
        >>> rendered = pm.render(prompt, topic="AI技术", items_count=10)
    """

    def __init__(self, prompts_dir: Optional[str] = None):
        """
        初始化Prompt管理器

        Args:
            prompts_dir: Prompt模板目录路径，None则使用默认路径
        """
        if prompts_dir is None:
            # 默认路径：项目根目录下的 configs/prompts
            current_file = Path(__file__).resolve()
            project_root = current_file.parent.parent.parent
            prompts_dir = project_root / "configs" / "prompts"

        self.prompts_dir = Path(prompts_dir)
        self._cache: Dict[str, str] = {}
        self._context_cache: Optional[str] = None

    def _get_template_path(self, template_name: str) -> Path:
        """
        获取模板文件路径

        Args:
            template_name: 模板名称（不含扩展名）

        Returns:
            模板文件路径
        """
        # 支持多种扩展名
        for ext in [".txt", ".md", ".j2"]:
            path = self.prompts_dir / f"{template_name}{ext}"
            if path.exists():
                return path
        return self.prompts_dir / f"{template_name}.txt"

    def load_template(self, template_name: str, use_cache: bool = True) -> str:
        """
        加载Prompt模板

        Args:
            template_name: 模板名称（不含扩展名）
            use_cache: 是否使用缓存

        Returns:
            模板内容

        Raises:
            FileNotFoundError: 模板文件不存在
        """
        if use_cache and template_name in self._cache:
            return self._cache[template_name]

        template_path = self._get_template_path(template_name)

        if not template_path.exists():
            raise FileNotFoundError(f"Template not found: {template_path}")

        with open(template_path, "r", encoding="utf-8") as f:
            content = f.read()

        if use_cache:
            self._cache[template_name] = content

        return content

    def load_game_context(self, use_cache: bool = True) -> str:
        """
        加载游戏行业上下文

        Args:
            use_cache: 是否使用缓存

        Returns:
            游戏行业上下文内容
        """
        if use_cache and self._context_cache is not None:
            return self._context_cache

        try:
            context = self.load_template("game_industry_context", use_cache)
        except FileNotFoundError:
            # 使用默认上下文
            context = self._get_default_game_context()

        if use_cache:
            self._context_cache = context

        return context

    def _get_default_game_context(self) -> str:
        """获取默认游戏行业上下文"""
        return """## 游戏行业背景

你是一名专业的游戏行业情报分析师，熟悉以下内容：

### 主要游戏品类
- 手游（MOBA、RPG、SLG、卡牌、休闲）
- PC游戏（Steam、Epic平台）
- 主机游戏（PlayStation、Xbox、Switch）
- 云游戏和Web3游戏

### 主要市场参与者
- 国内：腾讯、网易、米哈游、莉莉丝、叠纸、鹰角等
- 海外：暴雪、EA、育碧、索尼、任天堂、微软等

### 关键指标
- DAU/MAU（日活/月活）
- ARPU/LTV（用户价值）
- 留存率、付费率
- 下载量、收入排名

### 行业趋势关注点
- 新游发布和预约情况
- 版本更新和运营活动
- 政策法规变化（版号、未成年人保护）
- 技术趋势（AI、云游戏、元宇宙）
- 投融资和并购动态
"""

    def render(self, template: str, **kwargs) -> str:
        """
        渲染模板（变量替换）

        Args:
            template: 模板内容
            **kwargs: 模板变量

        Returns:
            渲染后的内容
        """
        try:
            # 使用 string.Template 进行变量替换
            t = Template(template)
            return t.safe_substitute(**kwargs)
        except Exception as e:
            # 如果Template失败，使用简单的字符串替换
            result = template
            for key, value in kwargs.items():
                placeholder = f"${{{key}}}"
                result = result.replace(placeholder, str(value))
            return result

    def render_with_context(
        self,
        template_name: str,
        game_context: Optional[str] = None,
        **kwargs
    ) -> str:
        """
        渲染模板并注入游戏行业上下文

        Args:
            template_name: 模板名称
            game_context: 自定义游戏上下文，None则使用默认
            **kwargs: 模板变量

        Returns:
            渲染后的完整Prompt
        """
        template = self.load_template(template_name)

        if game_context is None:
            game_context = self.load_game_context()

        # 注入游戏上下文
        full_prompt = f"""{game_context}

---

{template}"""

        # 变量替换
        return self.render(full_prompt, **kwargs)

    def build_cluster_analysis_prompt(
        self,
        cluster_topic: str,
        items: List[Dict[str, Any]],
        keywords: List[str],
        source_distribution: Dict[str, int],
        sentiment_distribution: Optional[Dict[str, int]] = None
    ) -> str:
        """
        构建聚类分析Prompt

        Args:
            cluster_topic: 聚类主题
            items: 聚类成员列表
            keywords: 主题关键词
            source_distribution: 来源分布
            sentiment_distribution: 情感分布

        Returns:
            分析Prompt
        """
        # 格式化items
        items_text = "\n\n".join([
            f"[{i+1}] {item.get('title', '无标题')}\n{item.get('content_text', item.get('content', ''))[:300]}..."
            for i, item in enumerate(items[:10])  # 最多取10条
        ])

        # 格式化来源分布
        source_text = ", ".join([f"{k}: {v}" for k, v in source_distribution.items()])

        # 格式化情感分布
        sentiment_text = ""
        if sentiment_distribution:
            sentiment_text = ", ".join([f"{k}: {v}" for k, v in sentiment_distribution.items()])

        return self.render_with_context(
            "weekly_topic_prompt",
            topic=cluster_topic,
            keywords=", ".join(keywords[:10]),
            items_count=len(items),
            items_text=items_text,
            source_distribution=source_text,
            sentiment_distribution=sentiment_text,
            item_ids=json.dumps([item.get('uuid') for item in items])
        )

    def clear_cache(self) -> None:
        """清除模板缓存"""
        self._cache.clear()
        self._context_cache = None

    def list_templates(self) -> List[str]:
        """
        列出所有可用模板

        Returns:
            模板名称列表
        """
        if not self.prompts_dir.exists():
            return []

        templates = []
        for ext in [".txt", ".md", ".j2"]:
            templates.extend([
                f.stem for f in self.prompts_dir.glob(f"*{ext}")
            ])
        return sorted(set(templates))


# 便捷函数
def get_prompt_manager(prompts_dir: Optional[str] = None) -> PromptManager:
    """
    获取Prompt管理器实例

    Args:
        prompts_dir: 模板目录路径

    Returns:
        PromptManager实例
    """
    return PromptManager(prompts_dir)
