"""
文件连接器
==========
支持 CSV / Excel / JSON / Parquet 文件的读写操作。
"""

import os
import glob
from typing import Any, Dict, List

import pandas as pd

from .base import BaseConnector
from data_middle_platform.common import get_logger, DataSourceError


class FileConnector(BaseConnector):
    """
    文件数据连接器

    配置示例:
        config = {
            "base_path": "./data",
            "file_type": "csv",          # csv / excel / json / parquet
            "encoding": "utf-8",
            "sheet_name": 0,             # Excel 专用
        }
    """

    SUPPORTED_TYPES = {"csv", "excel", "json", "parquet"}

    def __init__(self, name: str, config: Dict[str, Any]):
        super().__init__(name, config)
        self._base_path = config.get("base_path", "./data")
        self._file_type = config.get("file_type", "csv").lower()
        self._encoding = config.get("encoding", "utf-8")

    def connect(self) -> bool:
        if not os.path.exists(self._base_path):
            os.makedirs(self._base_path, exist_ok=True)
        self._connected = True
        self.logger.info(f"文件连接器 [{self.name}] 已连接: {self._base_path}")
        return True

    def disconnect(self) -> None:
        self._connected = False
        self.logger.info(f"文件连接器 [{self.name}] 已断开")

    def read(self, file_path: str = None, pattern: str = None,
             **kwargs) -> pd.DataFrame:
        if not self._connected:
            raise DataSourceError("未连接")
        frames = []
        files = []

        if file_path:
            full_path = os.path.join(self._base_path, file_path) if not os.path.isabs(file_path) else file_path
            files = sorted(glob.glob(full_path))
        elif pattern:
            full_pattern = os.path.join(self._base_path, pattern)
            files = sorted(glob.glob(full_pattern))

        if not files:
            raise ValueError(f"未找到匹配文件: {file_path or pattern}")

        for fp in files:
            df = self._read_single_file(fp, **kwargs)
            frames.append(df)

        if len(frames) == 1:
            result = frames[0]
        else:
            result = pd.concat(frames, ignore_index=True)
        self._records_read += len(result)
        self.logger.info(f"[{self.name}] 读取 {len(result)} 行, {len(files)} 个文件")
        return result

    def _read_single_file(self, path: str, **kwargs) -> pd.DataFrame:
        ft = kwargs.get("file_type", self._file_type)
        sheet = kwargs.get("sheet_name", self.config.get("sheet_name", 0))
        try:
            if ft == "csv":
                return pd.read_csv(path, encoding=self._encoding, **{k: v for k, v in kwargs.items() if k not in ("file_type", "sheet_name")})
            elif ft == "excel":
                return pd.read_excel(path, sheet_name=sheet, **{k: v for k, v in kwargs.items() if k not in ("file_type", "sheet_name")})
            elif ft == "json":
                return pd.read_json(path, encoding=self._encoding, **{k: v for k, v in kwargs.items() if k not in ("file_type", "sheet_name")})
            elif ft == "parquet":
                return pd.read_parquet(path, **{k: v for k, v in kwargs.items() if k not in ("file_type", "sheet_name")})
            else:
                raise DataSourceError(f"不支持的文件类型: {ft}")
        except Exception as e:
            self.logger.error(f"读取文件失败 [{path}]: {e}")
            raise DataSourceError(f"读取失败: {e}") from e

    def write(self, df: pd.DataFrame, file_path: str, **kwargs) -> int:
        if not self._connected:
            raise DataSourceError("未连接")
        if df.empty:
            raise ValueError("DataFrame 为空")
        full_path = os.path.join(self._base_path, file_path) if not os.path.isabs(file_path) else file_path
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        ft = kwargs.get("file_type", self._file_type)
        try:
            if ft == "csv":
                df.to_csv(full_path, index=False, encoding=self._encoding)
            elif ft == "excel":
                df.to_excel(full_path, index=False)
            elif ft == "json":
                df.to_json(full_path, orient="records", force_ascii=False)
            elif ft == "parquet":
                df.to_parquet(full_path, index=False)
            self._records_written += len(df)
            self.logger.info(f"[{self.name}] 写入 {len(df)} 行到 {full_path}")
            return len(df)
        except Exception as e:
            self.logger.error(f"写入文件失败 [{full_path}]: {e}")
            raise DataSourceError(f"写入失败: {e}") from e
