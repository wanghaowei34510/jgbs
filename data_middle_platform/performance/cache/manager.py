"""
缓存管理器
==========
多级缓存策略: 内存缓存 → 磁盘缓存 → 远程缓存 (Redis)。
支持 TTL、LRU 淘汰、缓存穿透保护。
"""

import os
import json
import time
import hashlib
import pickle
from typing import Any, Callable, Dict, Optional
from collections import OrderedDict
from functools import wraps

from data_middle_platform.common import get_logger, PerformanceError


class MemoryCache:
    """
    内存缓存 (LRU)

    特性:
      - LRU 淘汰策略
      - TTL 过期控制
      - 容量上限
    """

    def __init__(self, max_size: int = 10000, default_ttl: int = 3600):
        self._cache: OrderedDict = OrderedDict()
        self._expiry: Dict[str, float] = {}
        self._max_size = max_size
        self._default_ttl = default_ttl
        self._hits = 0
        self._misses = 0
        self.logger = get_logger("memory_cache")

    def get(self, key: str) -> Optional[Any]:
        """获取缓存值"""
        if key not in self._cache:
            self._misses += 1
            return None
        # 检查过期
        if key in self._expiry and time.time() > self._expiry[key]:
            self.delete(key)
            self._misses += 1
            return None
        # 移到最近使用
        self._cache.move_to_end(key)
        self._hits += 1
        return self._cache[key]

    def set(self, key: str, value: Any, ttl: int = 0) -> None:
        """设置缓存"""
        if key in self._cache:
            self._cache.move_to_end(key)
        self._cache[key] = value
        self._expiry[key] = time.time() + (ttl or self._default_ttl)
        # LRU 淘汰
        while len(self._cache) > self._max_size:
            oldest_key, _ = self._cache.popitem(last=False)
            self._expiry.pop(oldest_key, None)

    def delete(self, key: str) -> bool:
        """删除缓存"""
        if key in self._cache:
            del self._cache[key]
            self._expiry.pop(key, None)
            return True
        return False

    def clear(self) -> None:
        """清空缓存"""
        self._cache.clear()
        self._expiry.clear()

    @property
    def stats(self) -> Dict:
        total = self._hits + self._misses
        hit_rate = self._hits / total if total > 0 else 0.0
        return {
            "size": len(self._cache),
            "max_size": self._max_size,
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": round(hit_rate, 4),
        }


class CacheManager:
    """
    多级缓存管理器

    缓存层级:
      L1: 内存缓存 (最快，容量小)
      L2: 磁盘缓存 (中等速度，容量大)

    用法:
        cm = CacheManager()
        cm.set("user:123", {"name": "Alice"})
        data = cm.get("user:123")

        # 装饰器用法
        @cm.cached(ttl=300)
        def expensive_query(x):
            return heavy_computation(x)
    """

    def __init__(self, max_memory_size: int = 10000,
                 default_ttl: int = 3600,
                 disk_cache_path: str = "./cache"):
        self._l1 = MemoryCache(max_size=max_memory_size, default_ttl=default_ttl)
        self._disk_path = disk_cache_path
        self._default_ttl = default_ttl
        self.logger = get_logger("cache_manager")
        os.makedirs(disk_cache_path, exist_ok=True)

    def _make_key_hash(self, key: str) -> str:
        return hashlib.md5(key.encode()).hexdigest()

    def get(self, key: str) -> Optional[Any]:
        """获取缓存 (L1 → L2 逐级查找)"""
        # L1: 内存
        value = self._l1.get(key)
        if value is not None:
            return value

        # L2: 磁盘
        disk_file = os.path.join(self._disk_path, f"{self._make_key_hash(key)}.pkl")
        if os.path.exists(disk_file):
            try:
                with open(disk_file, "rb") as f:
                    data = pickle.load(f)
                if time.time() < data.get("expiry", 0):
                    value = data["value"]
                    self._l1.set(key, value)  # 回填 L1
                    return value
                else:
                    os.remove(disk_file)
            except Exception as e:
                self.logger.warning(f"磁盘缓存读取失败: {e}")
        return None

    def set(self, key: str, value: Any, ttl: int = 0,
            persist_to_disk: bool = False) -> None:
        """设置缓存"""
        _ttl = ttl or self._default_ttl
        self._l1.set(key, value, ttl=_ttl)

        if persist_to_disk:
            disk_file = os.path.join(self._disk_path, f"{self._make_key_hash(key)}.pkl")
            try:
                with open(disk_file, "wb") as f:
                    pickle.dump({"value": value, "expiry": time.time() + _ttl}, f)
            except Exception as e:
                self.logger.warning(f"磁盘缓存写入失败: {e}")

    def delete(self, key: str) -> None:
        """删除缓存"""
        self._l1.delete(key)
        disk_file = os.path.join(self._disk_path, f"{self._make_key_hash(key)}.pkl")
        if os.path.exists(disk_file):
            os.remove(disk_file)

    def clear(self, include_disk: bool = False) -> None:
        """清空缓存"""
        self._l1.clear()
        if include_disk:
            import glob
            for f in glob.glob(os.path.join(self._disk_path, "*.pkl")):
                os.remove(f)

    def cached(self, ttl: int = 3600, key_prefix: str = ""):
        """
        缓存装饰器

        用法:
            @cache_manager.cached(ttl=300, key_prefix="user")
            def get_user(user_id):
                ...
        """
        def decorator(fn: Callable) -> Callable:
            @wraps(fn)
            def wrapper(*args, **kwargs):
                # 生成缓存 key
                parts = [key_prefix or fn.__name__, str(args), str(sorted(kwargs.items()))]
                cache_key = ":".join(parts)
                result = self.get(cache_key)
                if result is not None:
                    return result
                result = fn(*args, **kwargs)
                self.set(cache_key, result, ttl=ttl)
                return result
            return wrapper
        return decorator

    @property
    def stats(self) -> Dict:
        return self._l1.stats
