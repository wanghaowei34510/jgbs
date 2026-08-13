"""
计算引擎
========
提供聚合分析、透视表、窗口函数等计算能力。
"""

import time
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
from dataclasses import dataclass, field

import pandas as pd
import numpy as np

from data_middle_platform.common import get_logger, timed_block


@dataclass
class ComputeJob:
    """计算任务描述"""
    job_id: str = ""
    name: str = ""
    status: str = "pending"
    started_at: str = ""
    finished_at: str = ""
    duration_sec: float = 0.0
    input_rows: int = 0
    output_rows: int = 0


class ComputeEngine:
    """
    计算引擎

    提供:
      - 聚合分析 (groupby + agg)
      - 透视表
      - 窗口函数
      - 自定义计算任务编排
      - 批量数据校验

    用法:
        engine = ComputeEngine()
        result = engine.aggregate(df, group_by="department",
                                  agg_funcs={"salary": "mean", "id": "count"})
    """

    def __init__(self):
        self._jobs: List[ComputeJob] = []
        self.logger = get_logger("compute_engine")

    def aggregate(self, df: pd.DataFrame, group_by: Union[str, List[str]],
                  agg_funcs: Dict[str, str]) -> pd.DataFrame:
        """聚合分析"""
        result = df.groupby(group_by).agg(agg_funcs).reset_index()
        self.logger.info(f"聚合: {group_by} → {len(result)} 行")
        return result

    def pivot(self, df: pd.DataFrame, index: str, columns: str,
              values: str, agg_func: str = "mean") -> pd.DataFrame:
        """透视表"""
        result = pd.pivot_table(df, index=index, columns=columns,
                                values=values, aggfunc=agg_func)
        self.logger.info(f"透视表: {index} × {columns}")
        return result

    def window(self, df: pd.DataFrame, partition_by: str, order_by: str,
               func: str = "rank", column: str = None) -> pd.DataFrame:
        """窗口函数"""
        result = df.copy()
        grouped = result.groupby(partition_by)
        if func == "rank":
            result[f"{column or 'rank'}"] = grouped[order_by].rank(method="dense")
        elif func == "row_number":
            result[f"{column or 'row_num'}"] = grouped.cumcount() + 1
        elif func == "cumsum":
            result[f"{column or 'cumsum'}"] = grouped[order_by].cumsum()
        elif func == "shift":
            result[f"{column or 'shift'}"] = grouped[order_by].shift(1)
        else:
            raise ValueError(f"不支持的窗口函数: {func}")
        self.logger.info(f"窗口函数 [{func}]: partition={partition_by}, {len(result)} 行")
        return result

    def quality_check(self, df: pd.DataFrame, rules: Dict = None) -> Dict:
        """数据质量检查"""
        report = {"total_rows": len(df), "total_columns": len(df.columns), "columns": {}}
        for col in df.columns:
            stats = {
                "null_count": int(df[col].isnull().sum()),
                "unique_count": int(df[col].nunique()),
                "dtype": str(df[col].dtype),
            }
            if pd.api.types.is_numeric_dtype(df[col]):
                stats["min"] = float(df[col].min())
                stats["max"] = float(df[col].max())
                stats["mean"] = float(df[col].mean())
            report["columns"][col] = stats
        dup_count = int(df.duplicated().sum())
        report["duplicate_rows"] = dup_count
        return report

    def run_batch(self, df: pd.DataFrame,
                  operations: List[Tuple[str, Callable[[pd.DataFrame], pd.DataFrame]]]) -> List[ComputeJob]:
        """批量执行计算任务"""
        current_df = df.copy()
        jobs = []
        for name, func in operations:
            job = ComputeJob(name=name, status="running", input_rows=len(current_df),
                             started_at=time.strftime("%Y-%m-%d %H:%M:%S"))
            start = time.perf_counter()
            try:
                current_df = func(current_df)
                job.status = "success"
                job.output_rows = len(current_df)
            except Exception as e:
                job.status = "failed"
                self.logger.error(f"批量任务 [{name}] 失败: {e}")
            job.duration_sec = round(time.perf_counter() - start, 4)
            jobs.append(job)
        self._jobs.extend(jobs)
        return jobs
