"""
通用工具模块
============
提供日志、异常类、通用工具函数等基础设施。
"""

import logging
import sys
import time
import functools
from typing import Any, Callable
from contextlib import contextmanager


def get_logger(name: str, level: str = None) -> logging.Logger:
    """获取日志记录器"""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        formatter = logging.Formatter(
            "[%(asctime)s] [%(name)s] [%(levelname)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(getattr(logging, level.upper() if level else "INFO"))
    return logger


# ===========================================================================
# 异常类
# ===========================================================================
class PlatformError(Exception):
    """平台基础异常"""
    def __init__(self, message: str, code: int = 500):
        self.message = message
        self.code = code
        super().__init__(message)


class DataSourceError(PlatformError):
    """数据源异常"""
    pass


class StorageError(PlatformError):
    """存储异常"""
    pass


class GovernanceError(PlatformError):
    """治理异常"""
    pass


class AuthenticationError(PlatformError):
    """认证异常"""
    def __init__(self, message: str, code: int = 401):
        super().__init__(message, code)


class ServiceError(PlatformError):
    """服务异常"""
    pass


class PerformanceError(PlatformError):
    """性能异常"""
    pass


# ===========================================================================
# 工具函数
# ===========================================================================
def timer(func: Callable) -> Callable:
    """函数计时装饰器"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        result = func(*args, **kwargs)
        elapsed = time.perf_counter() - start
        logging.getLogger(func.__module__).debug(f"{func.__name__} 耗时: {elapsed:.4f}s")
        return result
    return wrapper


@contextmanager
def timed_block(label: str):
    """代码块计时上下文管理器"""
    logger = get_logger("timer")
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed = time.perf_counter() - start
        logger.info(f"[{label}] 耗时: {elapsed:.4f}s")


def retry(max_retries: int = 3, delay: float = 1.0, backoff: float = 2.0,
          exceptions: tuple = (Exception,)):
    """重试装饰器"""
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            retries = 0
            current_delay = delay
            while retries < max_retries:
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    retries += 1
                    if retries >= max_retries:
                        raise
                    logging.getLogger(func.__module__).warning(
                        f"{func.__name__} 失败，{current_delay}s 后重试 ({retries}/{max_retries}): {e}"
                    )
                    time.sleep(current_delay)
                    current_delay *= backoff
        return wrapper
    return decorator


# ===========================================================================
# 基础模型
# ===========================================================================
class BaseModel:
    """基础模型类，提供 to_dict() 方法"""

    def to_dict(self) -> dict:
        """转换为字典（排除私有属性）"""
        return {k: v for k, v in self.__dict__.items() if not k.startswith('_')}

    def __repr__(self) -> str:
        attrs = ", ".join(f"{k}={v!r}" for k, v in self.to_dict().items())
        return f"{self.__class__.__name__}({attrs})"
