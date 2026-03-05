"""
SimHash 工具模块

实现SimHash算法用于内容指纹计算和相似度检测。
SimHash是一种局部敏感哈希算法，相似的内容会有相似的哈希值。
"""

import hashlib
import re
from typing import List, Optional, Set


class SimHash:
    """
    SimHash 实现

    用于计算文本的内容指纹，支持快速相似度检测。
    相似文本的SimHash值在汉明距离上会很接近。

    Attributes:
        hash_bits: 哈希位数，默认64位
        hash_value: 计算得到的SimHash值（整数形式）
        hash_str: 计算得到的SimHash值（字符串形式）

    Examples:
        >>> hash1 = SimHash("这是一段测试文本")
        >>> hash2 = SimHash("这是一段测试文本")
        >>> hash1.distance(hash2)
        0
        >>> hash3 = SimHash("这是另一段不同的文本")
        >>> hash1.distance(hash3) > 0
        True
    """

    def __init__(self, text: Optional[str] = None, hash_bits: int = 64):
        """
        初始化SimHash

        Args:
            text: 输入文本，为None时需要手动调用calculate
            hash_bits: 哈希位数，支持64位或128位
        """
        self.hash_bits = hash_bits
        self.hash_value: int = 0
        self.hash_str: str = ""

        if text is not None:
            self.calculate(text)

    def _tokenize(self, text: str) -> List[str]:
        """
        分词处理

        使用N-gram方法进行分词，适用于中文和英文。

        Args:
            text: 输入文本

        Returns:
            分词结果列表
        """
        # 清理文本
        text = re.sub(r'\s+', ' ', text.lower().strip())

        tokens = []

        # 中文按字分词（N-gram）
        # 英文按空格分词
        words = text.split()

        for word in words:
            if len(word) <= 3:
                # 短词直接加入
                if len(word) >= 2:
                    tokens.append(word)
            else:
                # 长词使用N-gram
                for i in range(len(word) - 2):
                    tokens.append(word[i:i+3])

        # 如果没有足够分词，尝试字符级N-gram
        if len(tokens) < 5 and len(text) >= 3:
            for i in range(len(text) - 2):
                char_ngram = text[i:i+3]
                if char_ngram.strip():  # 排除纯空白
                    tokens.append(char_ngram)

        return tokens

    def _hash_token(self, token: str) -> int:
        """
        计算单个token的哈希值

        Args:
            token: 输入token

        Returns:
            哈希值（整数）
        """
        # 使用MD5生成哈希 (用于SimHash指纹计算，非安全用途)
        md5_hash = hashlib.md5(token.encode('utf-8'), usedforsecurity=False).hexdigest()
        # 取前16位转换为整数（64位）
        return int(md5_hash[:16], 16)

    def calculate(self, text: str) -> "SimHash":
        """
        计算文本的SimHash值

        Args:
            text: 输入文本

        Returns:
            self，支持链式调用
        """
        if not text or not text.strip():
            self.hash_value = 0
            self.hash_str = "0" * (self.hash_bits // 4)
            return self

        tokens = self._tokenize(text)

        if not tokens:
            self.hash_value = 0
            self.hash_str = "0" * (self.hash_bits // 4)
            return self

        # 初始化向量
        vector = [0] * self.hash_bits

        # 统计token频率
        token_counts: dict = {}
        for token in tokens:
            token_counts[token] = token_counts.get(token, 0) + 1

        # 计算加权向量
        for token, count in token_counts.items():
            token_hash = self._hash_token(token)
            weight = count

            for i in range(self.hash_bits):
                bit = (token_hash >> i) & 1
                if bit == 1:
                    vector[i] += weight
                else:
                    vector[i] -= weight

        # 生成最终的SimHash值
        self.hash_value = 0
        for i in range(self.hash_bits):
            if vector[i] > 0:
                self.hash_value |= (1 << i)

        # 生成十六进制字符串表示
        self.hash_str = format(self.hash_value, f'0{self.hash_bits // 4}x')

        return self

    def distance(self, other: "SimHash") -> int:
        """
        计算与另一个SimHash的汉明距离

        Args:
            other: 另一个SimHash实例

        Returns:
            汉明距离（0表示完全相同）
        """
        if self.hash_bits != other.hash_bits:
            raise ValueError("Cannot compare SimHash with different bit lengths")

        xor = self.hash_value ^ other.hash_value
        distance = 0
        while xor:
            distance += xor & 1
            xor >>= 1
        return distance

    def similarity(self, other: "SimHash") -> float:
        """
        计算与另一个SimHash的相似度

        Args:
            other: 另一个SimHash实例

        Returns:
            相似度（0.0-1.0，1.0表示完全相同）
        """
        distance = self.distance(other)
        return 1.0 - (distance / self.hash_bits)

    def __str__(self) -> str:
        """字符串表示"""
        return self.hash_str

    def __repr__(self) -> str:
        """详细表示"""
        return f"SimHash({self.hash_str}, bits={self.hash_bits})"

    def __eq__(self, other: object) -> bool:
        """相等比较"""
        if not isinstance(other, SimHash):
            return NotImplemented
        return self.hash_value == other.hash_value and self.hash_bits == other.hash_bits

    def __hash__(self) -> int:
        """哈希值"""
        return hash((self.hash_value, self.hash_bits))


class SimHashIndex:
    """
    SimHash索引

    用于高效存储和查询SimHash值，支持快速查找相似内容。
    使用分桶策略加速查询。

    Attributes:
        hash_bits: SimHash位数
        bucket_size: 分桶大小（用于加速查询）
        buckets: 分桶存储

    Examples:
        >>> index = SimHashIndex()
        >>> index.add("id1", SimHash("测试文本1"))
        >>> index.add("id2", SimHash("测试文本2"))
        >>> similar = index.find_similar(SimHash("测试文本1"), max_distance=3)
    """

    def __init__(self, hash_bits: int = 64, bucket_size: int = 4):
        """
        初始化SimHash索引

        Args:
            hash_bits: SimHash位数
            bucket_size: 分桶大小，用于加速查询
        """
        self.hash_bits = hash_bits
        self.bucket_size = bucket_size
        self.num_buckets = hash_bits // bucket_size
        self.buckets: dict = {}
        self.items: dict = {}  # id -> SimHash

    def _get_bucket_keys(self, simhash: SimHash) -> List[str]:
        """
        获取SimHash对应的分桶键

        Args:
            simhash: SimHash实例

        Returns:
            分桶键列表
        """
        keys = []
        hash_str = simhash.hash_str

        # 将哈希值分成多个桶
        for i in range(self.num_buckets):
            start = i * self.bucket_size
            end = start + self.bucket_size
            # 确保不超出范围
            if end <= len(hash_str):
                key = f"{i}:{hash_str[start:end]}"
                keys.append(key)

        return keys

    def add(self, item_id: str, simhash: SimHash) -> None:
        """
        添加SimHash到索引

        Args:
            item_id: 项目唯一标识
            simhash: SimHash实例
        """
        if simhash.hash_bits != self.hash_bits:
            raise ValueError(f"SimHash bits mismatch: {simhash.hash_bits} != {self.hash_bits}")

        self.items[item_id] = simhash

        # 添加到分桶
        for key in self._get_bucket_keys(simhash):
            if key not in self.buckets:
                self.buckets[key] = set()
            self.buckets[key].add(item_id)

    def remove(self, item_id: str) -> bool:
        """
        从索引中移除项目

        Args:
            item_id: 项目唯一标识

        Returns:
            是否成功移除
        """
        if item_id not in self.items:
            return False

        simhash = self.items[item_id]
        del self.items[item_id]

        # 从分桶中移除
        for key in self._get_bucket_keys(simhash):
            if key in self.buckets:
                self.buckets[key].discard(item_id)
                if not self.buckets[key]:
                    del self.buckets[key]

        return True

    def find_similar(
        self,
        simhash: SimHash,
        max_distance: int = 3,
        limit: int = 10
    ) -> List[tuple]:
        """
        查找相似的SimHash

        Args:
            simhash: 查询的SimHash
            max_distance: 最大汉明距离
            limit: 返回结果数量限制

        Returns:
            [(item_id, distance), ...] 按距离排序
        """
        if simhash.hash_bits != self.hash_bits:
            raise ValueError(f"SimHash bits mismatch: {simhash.hash_bits} != {self.hash_bits}")

        # 候选集
        candidates: Set[str] = set()

        # 从分桶中收集候选
        for key in self._get_bucket_keys(simhash):
            if key in self.buckets:
                candidates.update(self.buckets[key])

        # 计算精确距离
        results = []
        for item_id in candidates:
            distance = simhash.distance(self.items[item_id])
            if distance <= max_distance:
                results.append((item_id, distance))

        # 按距离排序并限制数量
        results.sort(key=lambda x: x[1])
        return results[:limit]

    def exists_similar(self, simhash: SimHash, max_distance: int = 3) -> bool:
        """
        检查是否存在相似的SimHash

        Args:
            simhash: 查询的SimHash
            max_distance: 最大汉明距离

        Returns:
            是否存在相似项
        """
        similar = self.find_similar(simhash, max_distance, limit=1)
        return len(similar) > 0

    def __len__(self) -> int:
        """返回索引中的项目数量"""
        return len(self.items)

    def clear(self) -> None:
        """清空索引"""
        self.buckets.clear()
        self.items.clear()


def calculate_simhash(text: str, hash_bits: int = 64) -> str:
    """
    计算文本的SimHash值（便捷函数）

    Args:
        text: 输入文本
        hash_bits: 哈希位数

    Returns:
        SimHash字符串
    """
    return SimHash(text, hash_bits).hash_str


def hamming_distance(hash1: str, hash2: str) -> int:
    """
    计算两个SimHash字符串的汉明距离

    Args:
        hash1: 第一个SimHash字符串
        hash2: 第二个SimHash字符串

    Returns:
        汉明距离
    """
    if len(hash1) != len(hash2):
        raise ValueError("Hash strings must have the same length")

    # 转换为整数
    int1 = int(hash1, 16)
    int2 = int(hash2, 16)

    # 计算汉明距离
    xor = int1 ^ int2
    distance = 0
    while xor:
        distance += xor & 1
        xor >>= 1
    return distance
