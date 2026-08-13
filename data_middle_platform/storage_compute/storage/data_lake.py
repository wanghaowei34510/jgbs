"""
数据湖
======
非结构化/半结构化数据的统一存储，支持原始文件归档和检索。
"""

import os
import json
import time
import shutil
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field

import pandas as pd

from data_middle_platform.common import get_logger, StorageError, timed_block


@dataclass
class LakeAsset:
    """数据湖资产元信息"""
    asset_id: str = ""
    name: str = ""
    asset_type: str = ""
    source: str = ""
    path: str = ""
    size_bytes: int = 0
    format: str = ""
    tags: List[str] = field(default_factory=list)
    created_at: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)


class DataLake:
    """
    数据湖管理器

    功能:
      - 统一存储原始数据资产 (文件、数据集、模型等)
      - 资产注册与检索
      - 支持标签过滤

    用法:
        lake = DataLake("./data_lake")
        lake.store("raw_logs", "logs/2024-01.json", tags=["log", "2024"])
        assets = lake.search(tags=["log"])
    """

    def __init__(self, base_path: str = "./data_lake"):
        self.base_path = base_path
        self._assets: Dict[str, LakeAsset] = {}
        self._catalog_path = os.path.join(base_path, "_catalog.json")
        self.logger = get_logger("data_lake")
        os.makedirs(base_path, exist_ok=True)
        self._load_catalog()

    def _load_catalog(self):
        if os.path.exists(self._catalog_path):
            try:
                with open(self._catalog_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                for item in data:
                    asset = LakeAsset(**item)
                    self._assets[asset.asset_id] = asset
                self.logger.info(f"加载数据湖目录: {len(self._assets)} 个资产")
            except Exception as e:
                self.logger.warning(f"加载数据湖目录失败: {e}")

    def _save_catalog(self):
        data = [asset.to_dict() for asset in self._assets.values()] if hasattr(self, '_assets') else []
        with open(self._catalog_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def store(self, name: str, data: Any, asset_type: str = "dataset",
              source: str = "", tags: List[str] = None,
              metadata: Dict = None) -> LakeAsset:
        """存储数据资产"""
        asset_id = f"{int(time.time() * 1000)}"
        asset_dir = os.path.join(self.base_path, asset_id)
        os.makedirs(asset_dir, exist_ok=True)

        if isinstance(data, pd.DataFrame):
            file_path = os.path.join(asset_dir, "data.parquet")
            data.to_parquet(file_path, index=False)
            fmt = "parquet"
        elif isinstance(data, (str, bytes)):
            file_path = os.path.join(asset_dir, os.path.basename(name) if name else "data.bin")
            with open(file_path, "wb" if isinstance(data, bytes) else "w") as f:
                f.write(data)
            fmt = os.path.splitext(file_path)[1].lstrip(".")
        else:
            file_path = os.path.join(asset_dir, "data.json")
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            fmt = "json"

        size = os.path.getsize(file_path) if os.path.exists(file_path) else 0
        asset = LakeAsset(
            asset_id=asset_id, name=name, asset_type=asset_type,
            source=source, path=file_path, size_bytes=size,
            format=fmt, tags=tags or [], created_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            metadata=metadata or {},
        )
        self._assets[asset_id] = asset
        self._save_catalog()
        return asset

    def load(self, asset_id: str) -> pd.DataFrame:
        """加载数据资产"""
        asset = self._assets.get(asset_id)
        if not asset:
            raise StorageError(f"资产不存在: {asset_id}")
        if asset.format == "parquet":
            return pd.read_parquet(asset.path)
        elif asset.format == "csv":
            return pd.read_csv(asset.path)
        elif asset.format == "json":
            return pd.read_json(asset.path)
        else:
            raise StorageError(f"不支持的格式: {asset.format}")

    def search(self, name: str = None, tags: List[str] = None,
               asset_type: str = None) -> List[LakeAsset]:
        """搜索数据资产"""
        results = []
        for asset in self._assets.values():
            if name and name.lower() not in asset.name.lower():
                continue
            if tags and not set(tags).intersection(set(asset.tags)):
                continue
            if asset_type and asset.asset_type != asset_type:
                continue
            results.append(asset)
        return results

    def delete(self, asset_id: str) -> bool:
        """删除数据资产"""
        asset = self._assets.get(asset_id)
        if not asset:
            return False
        try:
            asset_dir = os.path.dirname(asset.path)
            if os.path.exists(asset_dir):
                shutil.rmtree(asset_dir)
            del self._assets[asset_id]
            self._save_catalog()
            self.logger.info(f"删除资产: {asset_id}")
            return True
        except Exception as e:
            self.logger.error(f"删除资产失败: {e}")
            return False

    def list_assets(self) -> List[LakeAsset]:
        return list(self._assets.values())
