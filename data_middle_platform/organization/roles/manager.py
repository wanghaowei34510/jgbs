"""
团队管理 (MySQL)
========
管理数据中台中的团队、成员、角色分配。
"""

import json
import time
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field
from enum import Enum

from data_middle_platform.common import get_logger, BaseModel, db


class MemberRole(str, Enum):
    OWNER = "owner"
    STEWARD = "steward"
    DEVELOPER = "developer"
    ANALYST = "analyst"
    OPERATOR = "operator"
    VIEWER = "viewer"


@dataclass
class TeamMember(BaseModel):
    username: str = ""
    display_name: str = ""
    email: str = ""
    department: str = ""
    roles: List[str] = field(default_factory=list)
    is_active: bool = True
    joined_at: str = ""


@dataclass
class Team(BaseModel):
    team_id: str = ""
    name: str = ""
    description: str = ""
    owner: str = ""
    members: List[str] = field(default_factory=list)
    data_domains: List[str] = field(default_factory=list)
    created_at: str = ""


class TeamManager:
    """团队管理器 (MySQL 后端)"""

    def __init__(self, storage_path: str = None):
        self._teams: Dict[str, Team] = {}
        self._members: Dict[str, TeamMember] = {}
        self.logger = get_logger("team_manager")
        self._load()

    def _load(self):
        try:
            rows = db.query_all("SELECT * FROM teams")
            for row in rows:
                team = Team(
                    team_id=row['team_id'],
                    name=row.get('name', ''),
                    description=row.get('description', '') or '',
                    owner=row.get('owner', '') or '',
                    members=json.loads(row['members_json']) if row.get('members_json') else [],
                    data_domains=json.loads(row['data_domains_json']) if row.get('data_domains_json') else [],
                    created_at=str(row.get('created_at', '')),
                )
                self._teams[team.team_id] = team

            rows = db.query_all("SELECT * FROM team_members")
            for row in rows:
                member = TeamMember(
                    username=row['username'],
                    display_name=row.get('display_name', '') or '',
                    email=row.get('email', '') or '',
                    department=row.get('department', '') or '',
                    roles=json.loads(row['roles_json']) if row.get('roles_json') else [],
                    is_active=bool(row.get('is_active', 1)),
                    joined_at=str(row.get('joined_at', '')),
                )
                self._members[member.username] = member

            self.logger.info(f"加载团队: {len(self._teams)} 个, 成员: {len(self._members)} 人")
        except Exception as e:
            self.logger.warning(f"加载团队数据失败: {e}")

    def _save_team(self, team: Team):
        db.execute(
            """INSERT INTO teams (team_id, name, description, owner, members_json, data_domains_json)
               VALUES (%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE
               name=VALUES(name), description=VALUES(description), owner=VALUES(owner),
               members_json=VALUES(members_json), data_domains_json=VALUES(data_domains_json)""",
            (team.team_id, team.name, team.description, team.owner,
             json.dumps(team.members, ensure_ascii=False),
             json.dumps(team.data_domains, ensure_ascii=False)),
        )

    def _save_member(self, member: TeamMember):
        db.execute(
            """INSERT INTO team_members (username, display_name, email, department, roles_json, is_active)
               VALUES (%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE
               display_name=VALUES(display_name), email=VALUES(email), department=VALUES(department),
               roles_json=VALUES(roles_json), is_active=VALUES(is_active)""",
            (member.username, member.display_name, member.email, member.department,
             json.dumps(member.roles, ensure_ascii=False), int(member.is_active)),
        )

    def register_member(self, username: str, display_name: str = "",
                        email: str = "", department: str = "",
                        roles: List[str] = None) -> TeamMember:
        member = TeamMember(
            username=username, display_name=display_name or username,
            email=email, department=department,
            roles=roles or [MemberRole.VIEWER.value],
            is_active=True, joined_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        )
        self._members[username] = member
        self._save_member(member)
        self.logger.info(f"注册成员: {username} ({display_name})")
        return member

    def get_member(self, username: str) -> Optional[TeamMember]:
        return self._members.get(username)

    def list_members(self, department: str = "", role: str = "") -> List[TeamMember]:
        results = []
        for m in self._members.values():
            if department and m.department != department:
                continue
            if role and role not in m.roles:
                continue
            results.append(m)
        return results

    def create_team(self, team_id: str, name: str, owner: str,
                    description: str = "", data_domains: List[str] = None) -> Team:
        team = Team(
            team_id=team_id, name=name, description=description,
            owner=owner, members=[owner],
            data_domains=data_domains or [],
            created_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        )
        self._teams[team_id] = team
        self._save_team(team)
        self.logger.info(f"创建团队: {team_id} ({name}), owner={owner}")
        return team

    def add_member(self, team_id: str, username: str, roles: List[str] = None) -> None:
        team = self._teams.get(team_id)
        if not team:
            raise ValueError(f"团队不存在: {team_id}")
        if username not in team.members:
            team.members.append(username)
        if username in self._members and roles:
            self._members[username].roles = list(set(self._members[username].roles + roles))
            self._save_member(self._members[username])
        self._save_team(team)
        self.logger.info(f"添加成员: {username} → {team_id}")

    def remove_member(self, team_id: str, username: str) -> None:
        team = self._teams.get(team_id)
        if team and username in team.members:
            team.members.remove(username)
            self._save_team(team)

    def get_team(self, team_id: str) -> Optional[Team]:
        return self._teams.get(team_id)

    def list_teams(self) -> List[Team]:
        return list(self._teams.values())

    def get_team_members(self, team_id: str) -> List[TeamMember]:
        team = self._teams.get(team_id)
        if not team:
            return []
        return [self._members[u] for u in team.members if u in self._members]
