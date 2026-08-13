"""
数据目录与元数据管理 (MySQL)
====================
统一管理数据资产的元数据信息，提供数据目录和检索。
"""

import json
import time
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field
from enum import Enum

from data_middle_platform.common import get_logger, GovernanceError, db


class ColumnType(str, Enum):
    STRING = "string"
    INTEGER = "integer"
    FLOAT = "float"
    BOOLEAN = "boolean"
    DATETIME = "datetime"
    UNKNOWN = "unknown"


@dataclass
class ColumnMeta:
    """字段级元数据"""
    name: str = ""
    data_type: str = "unknown"
    description: str = ""
    nullable: bool = True
    is_primary_key: bool = False
    is_partition_key: bool = False
    tags: List[str] = field(default_factory=list)


@dataclass
class TableMetadata:
    """表级元数据"""
    database: str = ""
    schema: str = ""
    table_name: str = ""
    description: str = ""
    owner: str = ""
    layer: str = ""
    columns: List[ColumnMeta] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    row_count: int = 0
    size_bytes: int = 0
    created_at: str = ""
    updated_at: str = ""
    properties: Dict[str, Any] = field(default_factory=dict)


class MetadataManager:
    """元数据管理器 (MySQL 后端)"""

    def __init__(self, storage_path: str = None):
        self.logger = get_logger("metadata_manager")
        self._tables: Dict[str, TableMetadata] = {}
        self._load()

    def _load(self):
        try:
            rows = db.query_all("SELECT * FROM metadata_catalog")
            for row in rows:
                cols_data = row.get("columns_json", "[]")
                cols = [ColumnMeta(**c) for c in json.loads(cols_data)] if cols_data else []
                tags = json.loads(row.get("tags_json", "[]")) if row.get("tags_json") else []
                props = json.loads(row.get("properties_json", "{}")) if row.get("properties_json") else {}
                meta = TableMetadata(
                    database=row.get("database_name", ""),
                    schema=row.get("schema_name", "public"),
                    table_name=row.get("table_name", ""),
                    description=row.get("description", "") or "",
                    owner=row.get("owner", "") or "",
                    layer=row.get("layer", "") or "",
                    columns=cols,
                    tags=tags,
                    row_count=row.get("row_count", 0),
                    size_bytes=row.get("size_bytes", 0),
                    created_at=str(row.get("created_at", "")),
                    updated_at=str(row.get("updated_at", "")),
                    properties=props,
                )
                key = f"{meta.database}.{meta.schema}.{meta.table_name}"
                self._tables[key] = meta
            self.logger.info(f"加载元数据: {len(self._tables)} 张表")
        except Exception as e:
            self.logger.warning(f"加载元数据失败: {e}")

    def _save_one(self, meta: TableMetadata):
        cols_json = json.dumps([c.__dict__ for c in meta.columns], ensure_ascii=False)
        tags_json = json.dumps(meta.tags, ensure_ascii=False)
        props_json = json.dumps(meta.properties, ensure_ascii=False)
        db.execute(
            """INSERT INTO metadata_catalog (database_name, schema_name, table_name, description, owner, layer,
               columns_json, tags_json, row_count, size_bytes, properties_json)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE description=VALUES(description), owner=VALUES(owner),
               layer=VALUES(layer), columns_json=VALUES(columns_json), tags_json=VALUES(tags_json),
               row_count=VALUES(row_count), size_bytes=VALUES(size_bytes), properties_json=VALUES(properties_json)""",
            (meta.database, meta.schema, meta.table_name, meta.description, meta.owner,
             meta.layer, cols_json, tags_json, meta.row_count, meta.size_bytes, props_json),
        )

    def register(self, meta: TableMetadata) -> None:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        if not meta.created_at:
            meta.created_at = now
        meta.updated_at = now
        key = f"{meta.database}.{meta.schema}.{meta.table_name}"
        self._tables[key] = meta
        self._save_one(meta)
        self.logger.info(f"注册元数据: {key}")

    def get(self, database: str = "", schema: str = "", table_name: str = "") -> Optional[TableMetadata]:
        key = f"{database}.{schema}.{table_name}"
        return self._tables.get(key)

    def search(self, keyword: str = "", layer: str = None, tags: List[str] = None,
               owner: str = None) -> List[TableMetadata]:
        results = []
        for meta in self._tables.values():
            if keyword and keyword.lower() not in meta.table_name.lower() and \
               keyword.lower() not in meta.description.lower():
                continue
            if layer and meta.layer != layer:
                continue
            if tags and not set(tags).intersection(set(meta.tags)):
                continue
            if owner and meta.owner != owner:
                continue
            results.append(meta)
        return results

    def list_all(self) -> List[TableMetadata]:
        return list(self._tables.values())


class DataCatalog:
    """数据目录 (封装管理器)"""

    def __init__(self, metadata_manager: MetadataManager):
        self._manager = metadata_manager
        self.logger = get_logger("data_catalog")

    def search(self, keyword: str = "", layer: str = None, tags: List[str] = None,
               owner: str = None) -> List[Dict]:
        results = []
        for m in self._manager.search(keyword=keyword, layer=layer, tags=tags, owner=owner):
            results.append({
                "database": m.database, "schema": m.schema, "table_name": m.table_name,
                "description": m.description, "layer": m.layer, "owner": m.owner,
                "columns": [c.name for c in m.columns], "tags": m.tags,
                "row_count": m.row_count, "updated_at": m.updated_at,
            })
        return results

    def get_detail(self, database: str = "", schema: str = "", table_name: str = "") -> Optional[Dict]:
        meta = self._manager.get(database=database, schema=schema, table_name=table_name)
        if not meta:
            return None
        base = meta.to_dict() if hasattr(meta, 'to_dict') else meta.__dict__
        return {
            **base,
            "columns": [c.__dict__ for c in meta.columns],
        }
