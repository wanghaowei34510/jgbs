"""
访问控制 (MySQL RBAC)
========
基于角色的访问控制 (RBAC)，支持细粒度权限管理。
"""

import json
import time
from typing import Any, Dict, List, Optional, Set
from dataclasses import dataclass, field
from enum import Enum

from data_middle_platform.common import get_logger, AuthenticationError, db


class Permission(str, Enum):
    READ = "read"
    WRITE = "write"
    DELETE = "delete"
    ADMIN = "admin"
    EXPORT = "export"


@dataclass
class Role:
    name: str = ""
    description: str = ""
    permissions: List[str] = field(default_factory=list)
    allowed_tables: List[str] = field(default_factory=list)
    denied_tables: List[str] = field(default_factory=list)
    denied_columns: Dict[str, List[str]] = field(default_factory=dict)


@dataclass
class User:
    username: str = ""
    roles: List[str] = field(default_factory=list)
    department: str = ""
    is_active: bool = True
    created_at: str = ""


class AccessController:
    """访问控制器 (MySQL RBAC)"""

    def __init__(self, storage_path: str = None):
        self._roles: Dict[str, Role] = {}
        self._users: Dict[str, User] = {}
        self.logger = get_logger("access_controller")
        self._load()

    def _load(self):
        try:
            rows = db.query_all("SELECT * FROM rbac_roles")
            for row in rows:
                role = Role(
                    name=row["name"],
                    description=row.get("description", "") or "",
                    permissions=json.loads(row.get("permissions_json", "[]")),
                    allowed_tables=json.loads(row.get("allowed_tables_json", "[]")),
                    denied_tables=json.loads(row.get("denied_tables_json", "[]")),
                    denied_columns=json.loads(row.get("denied_columns_json", "{}")),
                )
                self._roles[role.name] = role

            rows = db.query_all("SELECT * FROM rbac_users")
            for row in rows:
                user = User(
                    username=row["username"],
                    roles=json.loads(row.get("roles_json", "[]")),
                    department=row.get("department", "") or "",
                    is_active=bool(row.get("is_active", 1)),
                    created_at=str(row.get("created_at", "")),
                )
                self._users[user.username] = user
            self.logger.info(f"加载 RBAC: {len(self._roles)} 角色, {len(self._users)} 用户")
        except Exception as e:
            self.logger.warning(f"加载 RBAC 数据失败: {e}")

    def _save_role(self, role: Role):
        db.execute(
            """INSERT INTO rbac_roles (name, description, permissions_json, allowed_tables_json, denied_tables_json, denied_columns_json)
               VALUES (%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE
               description=VALUES(description), permissions_json=VALUES(permissions_json),
               allowed_tables_json=VALUES(allowed_tables_json), denied_tables_json=VALUES(denied_tables_json),
               denied_columns_json=VALUES(denied_columns_json)""",
            (role.name, role.description, json.dumps(role.permissions, ensure_ascii=False),
             json.dumps(role.allowed_tables, ensure_ascii=False),
             json.dumps(role.denied_tables, ensure_ascii=False),
             json.dumps(role.denied_columns, ensure_ascii=False)),
        )

    def _save_user(self, user: User):
        db.execute(
            """INSERT INTO rbac_users (username, roles_json, department, is_active)
               VALUES (%s,%s,%s,%s) ON DUPLICATE KEY UPDATE
               roles_json=VALUES(roles_json), department=VALUES(department), is_active=VALUES(is_active)""",
            (user.username, json.dumps(user.roles, ensure_ascii=False),
             user.department, int(user.is_active)),
        )

    def create_role(self, name: str, permissions: List[str] = None,
                    description: str = "", allowed_tables: List[str] = None,
                    denied_tables: List[str] = None) -> Role:
        role = Role(name=name, description=description,
                    permissions=permissions or [Permission.READ.value],
                    allowed_tables=allowed_tables or [],
                    denied_tables=denied_tables or [])
        self._roles[name] = role
        self._save_role(role)
        self.logger.info(f"创建角色: {name}")
        return role

    def assign_role(self, username: str, role_name: str) -> None:
        user = self._users.get(username)
        if not user:
            raise AuthenticationError(f"用户不存在: {username}")
        if role_name not in self._roles:
            raise AuthenticationError(f"角色不存在: {role_name}")
        if role_name not in user.roles:
            user.roles.append(role_name)
            self._save_user(user)
        self.logger.info(f"分配角色: {username} → {role_name}")

    def create_user(self, username: str, roles: List[str] = None,
                    department: str = "") -> User:
        user = User(username=username, roles=roles or [],
                    department=department, is_active=True,
                    created_at=time.strftime("%Y-%m-%d %H:%M:%S"))
        self._users[username] = user
        self._save_user(user)
        self.logger.info(f"创建用户: {username}")
        return user

    def disable_user(self, username: str) -> None:
        user = self._users.get(username)
        if user:
            user.is_active = False
            self._save_user(user)

    def check_permission(self, username: str, permission: str,
                         table: str = None, column: str = None) -> bool:
        user = self._users.get(username)
        if not user:
            raise AuthenticationError(f"用户不存在: {username}")
        if not user.is_active:
            return False
        all_permissions: Set[str] = set()
        all_allowed: List[str] = []
        all_denied_tables: List[str] = []
        all_denied_columns: Dict[str, List[str]] = {}
        for role_name in user.roles:
            role = self._roles.get(role_name)
            if role:
                all_permissions.update(role.permissions)
                all_allowed.extend(role.allowed_tables)
                all_denied_tables.extend(role.denied_tables)
                for tbl, cols in role.denied_columns.items():
                    all_denied_columns.setdefault(tbl, []).extend(cols)
        if permission not in all_permissions:
            return False
        if table and table in all_denied_tables:
            return False
        if table and column and column in all_denied_columns.get(table, []):
            return False
        return True

    def get_user_permissions(self, username: str) -> Dict:
        user = self._users.get(username)
        if not user:
            raise AuthenticationError(f"用户不存在: {username}")
        roles_info = []
        for rn in user.roles:
            role = self._roles.get(rn)
            if role:
                roles_info.append({"name": role.name, "permissions": role.permissions})
        return {"username": username, "is_active": user.is_active, "roles": roles_info}
