"""
数据血缘追踪 (MySQL)
============
记录数据在各层之间的转换关系，支持上下游追溯。
"""

import json
import time
from typing import Any, Dict, List, Optional, Set, Tuple
from dataclasses import dataclass, field

from data_middle_platform.common import get_logger, db


@dataclass
class LineageEdge:
    """血缘关系边"""
    source: str = ""
    target: str = ""
    transform_type: str = "etl"
    description: str = ""
    created_at: str = ""
    pipeline_name: str = ""


class DataLineage:
    """数据血缘管理器 (MySQL 后端)"""

    def __init__(self, storage_path: str = None):
        self._edges: List[LineageEdge] = []
        self.logger = get_logger("data_lineage")
        self._load()

    def _load(self):
        try:
            rows = db.query_all("SELECT * FROM lineage_edges")
            for row in rows:
                self._edges.append(LineageEdge(
                    source=row.get("source_table", ""),
                    target=row.get("target_table", ""),
                    transform_type=row.get("transform_type", "etl"),
                    description=row.get("description", "") or "",
                    created_at=str(row.get("created_at", "")),
                    pipeline_name=row.get("pipeline_name", "") or "",
                ))
            self.logger.info(f"加载血缘关系: {len(self._edges)} 条")
        except Exception as e:
            self.logger.warning(f"加载血缘关系失败: {e}")

    def add_edge(self, source: str, target: str, transform_type: str = "etl",
                 description: str = "", pipeline_name: str = "") -> LineageEdge:
        edge = LineageEdge(
            source=source, target=target, transform_type=transform_type,
            description=description, created_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            pipeline_name=pipeline_name,
        )
        self._edges.append(edge)
        db.execute(
            "INSERT INTO lineage_edges (source_table, target_table, transform_type, description, pipeline_name) VALUES (%s,%s,%s,%s,%s)",
            (source, target, transform_type, description, pipeline_name),
        )
        self.logger.info(f"添加血缘: {source} → {target}")
        return edge

    def trace_upstream(self, table: str, depth: int = 5) -> List[Dict]:
        visited: Set[str] = set()
        result: List[Dict] = []
        self._trace_up(table, visited, result, max_depth=depth)
        return result

    def _trace_up(self, table: str, visited: Set[str], result: List[Dict],
                  max_depth: int = 5, current_depth: int = 0):
        if table in visited or current_depth >= max_depth:
            return
        visited.add(table)
        for edge in self._edges:
            if edge.target == table:
                result.append({
                    "source": edge.source, "target": edge.target,
                    "transform_type": edge.transform_type,
                    "pipeline_name": edge.pipeline_name,
                    "depth": current_depth + 1,
                })
                self._trace_up(edge.source, visited, result, max_depth, current_depth + 1)

    def trace_downstream(self, table: str, depth: int = 5) -> List[Dict]:
        visited: Set[str] = set()
        result: List[Dict] = []
        self._trace_down(table, visited, result, max_depth=depth)
        return result

    def _trace_down(self, table: str, visited: Set[str], result: List[Dict],
                    max_depth: int = 5, current_depth: int = 0):
        if table in visited or current_depth >= max_depth:
            return
        visited.add(table)
        for edge in self._edges:
            if edge.source == table:
                result.append({
                    "source": edge.source, "target": edge.target,
                    "transform_type": edge.transform_type,
                    "pipeline_name": edge.pipeline_name,
                    "depth": current_depth + 1,
                })
                self._trace_down(edge.target, visited, result, max_depth, current_depth + 1)

    def get_full_lineage(self, table: str) -> Dict:
        return {
            "upstream": self.trace_upstream(table),
            "downstream": self.trace_downstream(table),
        }

    def to_dot(self) -> str:
        lines = ["digraph lineage {"]
        for edge in self._edges:
            lines.append(f'  "{edge.source}" -> "{edge.target}" [label="{edge.transform_type}"];')
        lines.append("}")
        return "\n".join(lines)

    def list_all_edges(self) -> List[LineageEdge]:
        return list(self._edges)
