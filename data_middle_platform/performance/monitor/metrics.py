"""
性能监控
========
指标采集、慢查询检测、系统资源监控。
"""

import os
import time
import json
import threading
from typing import Any, Callable, Dict, List, Optional
from dataclasses import dataclass, field
from collections import defaultdict
from contextlib import contextmanager

from data_middle_platform.common import get_logger, BaseModel


@dataclass
class MetricPoint(BaseModel):
    """指标数据点"""
    name: str = ""
    value: float = 0.0
    timestamp: str = ""
    labels: Dict[str, str] = field(default_factory=dict)


@dataclass
class SlowQuery(BaseModel):
    """慢查询记录"""
    query_name: str = ""
    duration_sec: float = 0.0
    threshold_sec: float = 0.0
    timestamp: str = ""
    detail: str = ""


class MetricsCollector:
    """
    指标采集器

    支持:
      - Counter (计数器): 只增不减
      - Gauge (仪表盘): 可增可减
      - Histogram (直方图): 记录分布

    用法:
        mc = MetricsCollector()
        mc.counter("requests_total").inc()
        mc.gauge("active_connections").set(42)
        mc.histogram("query_duration").observe(0.5)
    """

    def __init__(self):
        self._counters: Dict[str, float] = defaultdict(float)
        self._gauges: Dict[str, float] = {}
        self._histograms: Dict[str, List[float]] = defaultdict(list)
        self.logger = get_logger("metrics")

    # -----------------------------------------------------------------------
    # Counter
    # -----------------------------------------------------------------------
    def counter(self, name: str) -> "CounterMetric":
        return CounterMetric(self, name)

    def inc_counter(self, name: str, value: float = 1.0) -> None:
        self._counters[name] += value

    # -----------------------------------------------------------------------
    # Gauge
    # -----------------------------------------------------------------------
    def gauge(self, name: str) -> "GaugeMetric":
        return GaugeMetric(self, name)

    def set_gauge(self, name: str, value: float) -> None:
        self._gauges[name] = value

    # -----------------------------------------------------------------------
    # Histogram
    # -----------------------------------------------------------------------
    def histogram(self, name: str) -> "HistogramMetric":
        return HistogramMetric(self, name)

    def observe(self, name: str, value: float) -> None:
        self._histograms[name].append(value)

    # -----------------------------------------------------------------------
    # 查询
    # -----------------------------------------------------------------------
    def get_counter(self, name: str) -> float:
        return self._counters.get(name, 0.0)

    def get_gauge(self, name: str) -> float:
        return self._gauges.get(name, 0.0)

    def get_histogram_stats(self, name: str) -> Dict:
        values = self._histograms.get(name, [])
        if not values:
            return {"count": 0, "min": 0, "max": 0, "avg": 0, "p50": 0, "p95": 0, "p99": 0}
        sorted_vals = sorted(values)
        n = len(sorted_vals)
        return {
            "count": n,
            "min": sorted_vals[0],
            "max": sorted_vals[-1],
            "avg": sum(sorted_vals) / n,
            "p50": sorted_vals[int(n * 0.5)],
            "p95": sorted_vals[min(int(n * 0.95), n - 1)],
            "p99": sorted_vals[min(int(n * 0.99), n - 1)],
        }

    def snapshot(self) -> Dict:
        """获取所有指标快照"""
        return {
            "counters": dict(self._counters),
            "gauges": dict(self._gauges),
            "histograms": {k: self.get_histogram_stats(k) for k in self._histograms},
        }


class CounterMetric:
    def __init__(self, collector: MetricsCollector, name: str):
        self._collector = collector
        self._name = name

    def inc(self, value: float = 1.0):
        self._collector.inc_counter(self._name, value)


class GaugeMetric:
    def __init__(self, collector: MetricsCollector, name: str):
        self._collector = collector
        self._name = name

    def set(self, value: float):
        self._collector.set_gauge(self._name, value)

    def inc(self, value: float = 1.0):
        current = self._collector.get_gauge(self._name)
        self._collector.set_gauge(self._name, current + value)

    def dec(self, value: float = 1.0):
        current = self._collector.get_gauge(self._name)
        self._collector.set_gauge(self._name, current - value)


class HistogramMetric:
    def __init__(self, collector: MetricsCollector, name: str):
        self._collector = collector
        self._name = name

    def observe(self, value: float):
        self._collector.observe(self._name, value)


class PerformanceMonitor:
    """
    性能监控器

    功能:
      - 函数执行时间监控
      - 慢查询检测
      - 资源使用监控
      - 性能报告生成

    用法:
        monitor = PerformanceMonitor(slow_threshold=1.0)
        with monitor.track("data_sync"):
            sync_data()
        report = monitor.report()
    """

    def __init__(self, slow_threshold: float = 1.0,
                 storage_path: str = "./monitor_data"):
        self._metrics = MetricsCollector()
        self._slow_queries: List[SlowQuery] = []
        self._slow_threshold = slow_threshold
        self._storage_path = storage_path
        self.logger = get_logger("perf_monitor")
        os.makedirs(storage_path, exist_ok=True)

    @contextmanager
    def track(self, operation_name: str):
        """
        上下文管理器: 追踪操作耗时

        用法:
            with monitor.track("etl_job"):
                run_etl()
        """
        self._metrics.inc_counter(f"{operation_name}.total")
        self._metrics.set_gauge(f"{operation_name}.active", 1)
        start = time.perf_counter()
        try:
            yield
        finally:
            duration = time.perf_counter() - start
            self._metrics.observe(f"{operation_name}.duration", duration)
            self._metrics.set_gauge(f"{operation_name}.active", 0)

            if duration > self._slow_threshold:
                sq = SlowQuery(
                    query_name=operation_name,
                    duration_sec=round(duration, 4),
                    threshold_sec=self._slow_threshold,
                    timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
                )
                self._slow_queries.append(sq)
                self.logger.warning(f"慢操作: [{operation_name}] {duration:.3f}s")

    def track_fn(self, fn: Callable, name: str = None) -> Callable:
        """装饰器: 追踪函数执行"""
        op_name = name or fn.__name__

        def wrapper(*args, **kwargs):
            with self.track(op_name):
                return fn(*args, **kwargs)
        return wrapper

    def report(self) -> Dict:
        """生成性能报告"""
        snapshot = self._metrics.snapshot()
        return {
            "metrics": snapshot,
            "slow_queries": [sq.to_dict() for sq in self._slow_queries[-50:]],
            "slow_query_count": len(self._slow_queries),
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }

    def save_report(self, filename: str = "perf_report.json") -> str:
        """保存性能报告到文件"""
        report = self.report()
        path = os.path.join(self._storage_path, filename)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        self.logger.info(f"性能报告已保存: {path}")
        return path

    @property
    def metrics(self) -> MetricsCollector:
        return self._metrics
