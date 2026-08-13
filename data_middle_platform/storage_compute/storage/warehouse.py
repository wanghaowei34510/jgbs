"""
数据仓库 - 分层存储 (MySQL)
===================
实现 ODS / DWD / DWS / ADS 的分层数据仓库架构。
每一层在 MySQL 中存储，支持动态列。
"""

import json
import time
from typing import Any, Callable, Dict, List, Optional
from enum import Enum
from dataclasses import dataclass, field

import pandas as pd

from data_middle_platform.common import get_logger, StorageError, timed_block, db


class WarehouseLayer(str, Enum):
    """数据仓库层"""
    ODS = "ods"
    DWD = "dwd"
    DWS = "dws"
    ADS = "ads"


@dataclass
class TableMeta:
    """表元信息"""
    name: str = ""
    layer: str = ""
    partition_key: str = ""
    description: str = ""
    row_count: int = 0
    size_bytes: int = 0
    created_at: str = ""
    updated_at: str = ""
    columns: List[str] = field(default_factory=list)


class DataWarehouse:
    """
    数据仓库管理器 (MySQL 后端)

    分层架构:
        ODS (原始层)  → 原始数据导入，不做任何修改
        DWD (明细层)  → 经过清洗、标准化、去重
        DWS (汇总层)  → 经过聚合汇总
        ADS (应用层)  → 供具体业务报表/应用的结果

    用法:
        dw = DataWarehouse()
        dw.ingest("ods", "user_events", df)
        cleaned = dw.read("dwd", "user_events")
    """

    LAYER_ORDER = [WarehouseLayer.ODS, WarehouseLayer.DWD, WarehouseLayer.DWS, WarehouseLayer.ADS]

    def __init__(self, base_path: str = None, file_format: str = None, compression: str = None):
        self.logger = get_logger("data_warehouse")
        self._tables: Dict[str, TableMeta] = {}
        self._load_meta()
        self.logger.info(f"数据仓库初始化完成, {len(self._tables)} 张表")

    def _load_meta(self):
        try:
            rows = db.query_all("SELECT * FROM dw_tables")
            for row in rows:
                key = f"{row['layer']}.{row['table_name']}"
                cols = json.loads(row.get("columns_json", "[]"))
                self._tables[key] = TableMeta(
                    name=row["table_name"],
                    layer=row["layer"],
                    description=row.get("description", "") or "",
                    row_count=row.get("row_count", 0),
                    columns=cols if isinstance(cols, list) else [],
                    created_at=str(row.get("created_at", "")),
                    updated_at=str(row.get("updated_at", "")),
                )
            self.logger.info(f"加载仓库元数据: {len(self._tables)} 张表")
        except Exception as e:
            self.logger.warning(f"加载仓库元数据失败: {e}")

    def ingest(self, layer: str, table_name: str, df: pd.DataFrame,
               partition_key: str = None, description: str = None) -> int:
        """导入数据到指定层"""
        columns = list(df.columns)
        data_json = df.to_json(orient="records", force_ascii=False)
        columns_json = json.dumps(columns, ensure_ascii=False)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        table_key = f"{layer}.{table_name}"

        try:
            existing = self._tables.get(table_key)
            if existing:
                db.execute(
                    "UPDATE dw_tables SET data_json=%s, columns_json=%s, row_count=%s, updated_at=%s WHERE layer=%s AND table_name=%s",
                    (data_json, columns_json, len(df), now, layer, table_name),
                )
                existing.row_count = len(df)
                existing.columns = columns
                existing.updated_at = now
            else:
                db.execute(
                    "INSERT INTO dw_tables (layer, table_name, description, row_count, columns_json, data_json, created_at, updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (layer, table_name, description or "", len(df), columns_json, data_json, now, now),
                )
                self._tables[table_key] = TableMeta(
                    name=table_name, layer=layer, description=description or "",
                    row_count=len(df), columns=columns, created_at=now, updated_at=now,
                )
            self.logger.info(f"写入 [{table_key}]: {len(df)} 行")
            return len(df)
        except Exception as e:
            self.logger.error(f"写入 [{table_key}] 失败: {e}")
            raise StorageError(f"写入失败: {e}") from e

    def read(self, layer: str, table_name: str, columns: List[str] = None,
             filters: Dict = None) -> pd.DataFrame:
        """从指定层读取数据"""
        row = db.query_one("SELECT * FROM dw_tables WHERE layer=%s AND table_name=%s", (layer, table_name))
        if not row:
            raise StorageError(f"表不存在: {layer}.{table_name}")
        try:
            data = json.loads(row.get("data_json", "[]"))
            df = pd.DataFrame(data)
            if columns:
                valid_cols = [c for c in columns if c in df.columns]
                df = df[valid_cols]
            self.logger.info(f"读取 [{layer}.{table_name}]: {len(df)} 行")
            return df
        except Exception as e:
            self.logger.error(f"读取 [{layer}.{table_name}] 失败: {e}")
            raise StorageError(f"读取失败: {e}") from e

    def promote(self, source_layer: str, table_name: str,
                transform_fn: Callable = None) -> None:
        """将数据从当前层提升到下一层"""
        source_idx = self.LAYER_ORDER.index(WarehouseLayer(source_layer))
        if source_idx >= len(self.LAYER_ORDER) - 1:
            raise StorageError(f"已在最高层: {source_layer}")
        target_layer = self.LAYER_ORDER[source_idx + 1].value
        df = self.read(source_layer, table_name)
        if transform_fn:
            df = transform_fn(df)
        self.ingest(target_layer, table_name, df)
        self.logger.info(f"提升 [{table_name}]: {source_layer} → {target_layer}, {len(df)} 行")

    def list_tables(self, layer: str = None) -> List[TableMeta]:
        if layer:
            return [m for m in self._tables.values() if m.layer == layer]
        return list(self._tables.values())

    def get_table_meta(self, layer: str, table_name: str) -> Optional[TableMeta]:
        return self._tables.get(f"{layer}.{table_name}")

    def table_exists(self, layer: str, table_name: str) -> bool:
        return f"{layer}.{table_name}" in self._tables
