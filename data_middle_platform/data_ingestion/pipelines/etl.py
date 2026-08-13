"""
ETL Pipeline
=============
提供可编排的 Extract → Transform → Load 数据管道。
支持步骤式执行、错误处理、执行日志。
"""

import time
from typing import Any, Callable, Dict, List, Optional
from dataclasses import dataclass, field
from enum import Enum

import pandas as pd

from data_middle_platform.common import get_logger


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class StepResult:
    """单个步骤的执行结果"""
    step_name: str = ""
    status: StepStatus = StepStatus.PENDING
    rows_in: int = 0
    rows_out: int = 0
    duration_sec: float = 0.0
    error_message: str = ""


@dataclass
class PipelineResult:
    """Pipeline 整体执行结果"""
    pipeline_name: str = ""
    status: str = "pending"
    total_duration_sec: float = 0.0
    step_results: List[StepResult] = field(default_factory=list)
    final_row_count: int = 0


class ETLStep:
    """
    ETL 管道中的单个步骤

    用法:
        step = ETLStep(
            name="清洗空值",
            transform_fn=lambda df: df.dropna(subset=["id"]),
        )
    """

    def __init__(self, name: str, transform_fn: Callable[[pd.DataFrame], pd.DataFrame],
                 on_error: str = "raise"):
        self.name = name
        self.transform_fn = transform_fn
        self.on_error = on_error
        self.logger = get_logger(f"etl_step.{name}")

    def execute(self, df: pd.DataFrame) -> StepResult:
        result = StepResult(step_name=self.name, status=StepStatus.RUNNING)
        result.rows_in = len(df)
        start = time.perf_counter()
        try:
            output_df = self.transform_fn(df)
            result.rows_out = len(output_df)
            result.status = StepStatus.SUCCESS
            result.duration_sec = round(time.perf_counter() - start, 4)
            self.logger.info(f"[{self.name}] 完成: {result.rows_in} → {result.rows_out} 行, {result.duration_sec}s")
            return result, output_df
        except Exception as e:
            result.status = StepStatus.FAILED
            result.duration_sec = round(time.perf_counter() - start, 4)
            result.error_message = str(e)
            self.logger.error(f"[{self.name}] 失败: {e}")
            if self.on_error == "raise":
                raise
            return result, df


class ETLPipeline:
    """
    ETL 管道管理器

    用法:
        pipeline = ETLPipeline("用户数据清洗")
        pipeline.add_step(ETLStep("去重", lambda df: df.drop_duplicates()))
        pipeline.add_step(ETLStep("过滤", lambda df: df[df["age"] > 0]))
        result_df, report = pipeline.run(source_df)
    """

    def __init__(self, name: str = "default"):
        self.name = name
        self.steps: List[ETLStep] = []
        self.logger = get_logger(f"etl_pipeline.{name}")

    def add_step(self, step: ETLStep) -> None:
        self.steps.append(step)

    def add_transform(self, name: str, fn: Callable[[pd.DataFrame], pd.DataFrame],
                      on_error: str = "raise") -> None:
        self.steps.append(ETLStep(name=name, transform_fn=fn, on_error=on_error))

    def run(self, df: pd.DataFrame) -> tuple:
        self.logger.info(f"Pipeline [{self.name}] 开始执行, {len(self.steps)} 个步骤, 输入 {len(df)} 行")
        pipeline_result = PipelineResult(pipeline_name=self.name)
        start = time.perf_counter()
        current_df = df.copy()

        for step in self.steps:
            step_result, current_df = step.execute(current_df)
            pipeline_result.step_results.append(step_result)
            if step_result.status == StepStatus.FAILED:
                pipeline_result.status = "failed"
                break

        pipeline_result.total_duration_sec = round(time.perf_counter() - start, 4)
        pipeline_result.final_row_count = len(current_df)
        if pipeline_result.status != "failed":
            pipeline_result.status = "success"
        self.logger.info(f"Pipeline [{self.name}] 完成: {pipeline_result.status}, "
                         f"{pipeline_result.final_row_count} 行, {pipeline_result.total_duration_sec}s")
        return current_df, pipeline_result

    # -----------------------------------------------------------------------
    # 常用 Transform 工厂
    # -----------------------------------------------------------------------
    @staticmethod
    def deduplicate(subset: List[str] = None) -> Callable:
        def fn(df):
            return df.drop_duplicates(subset=subset)
        return fn

    @staticmethod
    def filter_nulls(subset: List[str] = None) -> Callable:
        def fn(df):
            return df.dropna(subset=subset)
        return fn

    @staticmethod
    def rename_columns(mapping: Dict[str, str]) -> Callable:
        def fn(df):
            return df.rename(columns=mapping)
        return fn

    @staticmethod
    def add_column(name: str, value: Any) -> Callable:
        def fn(df):
            df = df.copy()
            df[name] = value
            return df
        return fn

    @staticmethod
    def filter_rows(condition_fn: Callable[[pd.DataFrame], pd.Series]) -> Callable:
        def fn(df):
            return df[condition_fn(df)]
        return fn

    @staticmethod
    def sort_values(by: str, ascending: bool = True) -> Callable:
        def fn(df):
            return df.sort_values(by=by, ascending=ascending)
        return fn
