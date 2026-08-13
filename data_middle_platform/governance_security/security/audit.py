"""
审计日志 (MySQL)
========
记录数据中台所有关键操作，提供审计轨迹。
"""

import json
import time
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field
from datetime import datetime

from data_middle_platform.common import get_logger, db


@dataclass
class AuditEntry:
    """审计日志条目"""
    timestamp: str = ""
    user: str = ""
    action: str = ""
    resource: str = ""
    detail: str = ""
    ip_address: str = ""
    status: str = "success"
    metadata: Dict[str, Any] = field(default_factory=dict)


class AuditLogger:
    """审计日志管理器 (MySQL 后端)"""

    def __init__(self, storage_path: str = None):
        self._buffer: List[AuditEntry] = []
        self._flush_interval = 10
        self.logger = get_logger("audit_logger")

    def log(self, user: str, action: str, resource: str = "",
            detail: str = "", ip_address: str = "", status: str = "success",
            metadata: Dict = None) -> None:
        entry = AuditEntry(
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f"),
            user=user, action=action, resource=resource,
            detail=detail, ip_address=ip_address, status=status,
            metadata=metadata or {},
        )
        self._buffer.append(entry)
        if len(self._buffer) >= self._flush_interval:
            self.flush()

    def flush(self) -> None:
        if not self._buffer:
            return
        data = []
        for entry in self._buffer:
            data.append((
                entry.timestamp, entry.user, entry.action, entry.resource,
                entry.detail, entry.ip_address, entry.status,
                json.dumps(entry.metadata, ensure_ascii=False),
            ))
        try:
            db.execute_many(
                """INSERT INTO audit_logs (timestamp, user, action, resource, detail, ip_address, status, metadata_json)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                data,
            )
        except Exception as e:
            self.logger.error(f"审计日志写入失败: {e}")
        count = len(self._buffer)
        self._buffer.clear()
        self.logger.info(f"审计日志刷新: {count} 条")

    def query(self, user: str = None, action: str = None, resource: str = None,
              start_time: str = None, end_time: str = None, status: str = None,
              limit: int = 100) -> List[AuditEntry]:
        self.flush()
        conditions = []
        params = []
        if user:
            conditions.append("user = %s")
            params.append(user)
        if action:
            conditions.append("action = %s")
            params.append(action)
        if resource:
            conditions.append("resource LIKE %s")
            params.append(f"%{resource}%")
        if start_time:
            conditions.append("timestamp >= %s")
            params.append(start_time)
        if end_time:
            conditions.append("timestamp <= %s")
            params.append(end_time)
        if status:
            conditions.append("status = %s")
            params.append(status)
        where = " AND ".join(conditions) if conditions else "1=1"
        sql = f"SELECT * FROM audit_logs WHERE {where} ORDER BY timestamp DESC LIMIT %s"
        params.append(limit)
        rows = db.query_all(sql, tuple(params))
        results = []
        for row in rows:
            results.append(AuditEntry(
                timestamp=str(row.get("timestamp", "")),
                user=row.get("user", ""),
                action=row.get("action", ""),
                resource=row.get("resource", ""),
                detail=row.get("detail", ""),
                ip_address=row.get("ip_address", ""),
                status=row.get("status", ""),
                metadata=json.loads(row.get("metadata_json", "{}")),
            ))
        return results

    def get_summary(self, days: int = 7) -> Dict:
        entries = self.query(start_time=f"{days} days ago")
        summary = {"total": len(entries), "by_action": {}, "by_user": {}, "by_status": {}}
        for entry in entries:
            summary["by_action"][entry.action] = summary["by_action"].get(entry.action, 0) + 1
            summary["by_user"][entry.user] = summary["by_user"].get(entry.user, 0) + 1
            summary["by_status"][entry.status] = summary["by_status"].get(entry.status, 0) + 1
        return summary
