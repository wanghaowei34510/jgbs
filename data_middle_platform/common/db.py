"""
MySQL 数据库连接管理
===================
统一管理数据中台的 MySQL 连接和表初始化。
所有模块的持久化存储均通过此模块访问 MySQL。
"""

import json
import pymysql
from pymysql.cursors import DictCursor
from typing import List, Dict, Optional, Any
from contextlib import contextmanager

from data_middle_platform.common import get_logger

logger = get_logger("mysql_pool")

# 默认连接配置
DEFAULT_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "wanghw3451",
    "database": "data_middle_platform",
    "charset": "utf8mb4",
    "autocommit": True,
}

_connection_config = dict(DEFAULT_CONFIG)


def configure(host=None, port=None, user=None, password=None, database=None):
    """修改连接配置"""
    global _connection_config
    if host: _connection_config["host"] = host
    if port: _connection_config["port"] = port
    if user: _connection_config["user"] = user
    if password: _connection_config["password"] = password
    if database: _connection_config["database"] = database


def get_connection():
    """获取数据库连接"""
    return pymysql.connect(**_connection_config, cursorclass=DictCursor)


@contextmanager
def get_cursor(commit=True):
    """获取游标的上下文管理器"""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        yield conn, cursor
        if commit:
            conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        cursor.close()
        conn.close()


def execute(sql: str, params: tuple = None, fetch: bool = False) -> Any:
    """执行 SQL"""
    with get_cursor() as (conn, cursor):
        cursor.execute(sql, params)
        if fetch:
            return cursor.fetchall()
        return cursor.lastrowid


def execute_many(sql: str, data: list) -> int:
    """批量执行"""
    with get_cursor() as (conn, cursor):
        cursor.executemany(sql, data)
        return cursor.rowcount


def query_one(sql: str, params: tuple = None) -> Optional[Dict]:
    """查询单条"""
    with get_cursor() as (conn, cursor):
        cursor.execute(sql, params)
        return cursor.fetchone()


def query_all(sql: str, params: tuple = None) -> List[Dict]:
    """查询多条"""
    with get_cursor() as (conn, cursor):
        cursor.execute(sql, params)
        return cursor.fetchall()


# ===========================================================================
# 建表初始化
# ===========================================================================
DDL_STATEMENTS = [
    # 数据仓库表 (动态列，用 JSON 存储数据)
    """
    CREATE TABLE IF NOT EXISTS dw_tables (
        id INT AUTO_INCREMENT PRIMARY KEY,
        layer VARCHAR(20) NOT NULL,
        table_name VARCHAR(200) NOT NULL,
        description TEXT,
        row_count INT DEFAULT 0,
        columns_json TEXT,
        data_json LONGTEXT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        UNIQUE KEY uk_layer_table (layer, table_name)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 元数据
    """
    CREATE TABLE IF NOT EXISTS metadata_catalog (
        id INT AUTO_INCREMENT PRIMARY KEY,
        database_name VARCHAR(200) DEFAULT '',
        schema_name VARCHAR(200) DEFAULT 'public',
        table_name VARCHAR(200) NOT NULL,
        description TEXT,
        owner VARCHAR(200) DEFAULT '',
        layer VARCHAR(20) DEFAULT '',
        columns_json TEXT,
        tags_json TEXT,
        row_count INT DEFAULT 0,
        size_bytes BIGINT DEFAULT 0,
        properties_json TEXT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        UNIQUE KEY uk_meta (database_name, schema_name, table_name)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 数据血缘
    """
    CREATE TABLE IF NOT EXISTS lineage_edges (
        id INT AUTO_INCREMENT PRIMARY KEY,
        source_table VARCHAR(500) NOT NULL,
        target_table VARCHAR(500) NOT NULL,
        transform_type VARCHAR(50) DEFAULT 'etl',
        description TEXT,
        pipeline_name VARCHAR(200) DEFAULT '',
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # RBAC 角色
    """
    CREATE TABLE IF NOT EXISTS rbac_roles (
        name VARCHAR(100) PRIMARY KEY,
        description VARCHAR(500) DEFAULT '',
        permissions_json TEXT,
        allowed_tables_json TEXT,
        denied_tables_json TEXT,
        denied_columns_json TEXT
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # RBAC 用户
    """
    CREATE TABLE IF NOT EXISTS rbac_users (
        username VARCHAR(200) PRIMARY KEY,
        roles_json TEXT,
        department VARCHAR(200) DEFAULT '',
        is_active TINYINT(1) DEFAULT 1,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 审计日志
    """
    CREATE TABLE IF NOT EXISTS audit_logs (
        id INT AUTO_INCREMENT PRIMARY KEY,
        timestamp DATETIME(6) DEFAULT CURRENT_TIMESTAMP(6),
        user VARCHAR(200) DEFAULT '',
        action VARCHAR(100) DEFAULT '',
        resource VARCHAR(500) DEFAULT '',
        detail TEXT,
        ip_address VARCHAR(50) DEFAULT '',
        status VARCHAR(20) DEFAULT 'success',
        metadata_json TEXT,
        INDEX idx_user (user),
        INDEX idx_action (action),
        INDEX idx_ts (timestamp)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 团队
    """
    CREATE TABLE IF NOT EXISTS teams (
        team_id VARCHAR(200) PRIMARY KEY,
        name VARCHAR(200) NOT NULL,
        description TEXT,
        owner VARCHAR(200) DEFAULT '',
        members_json TEXT,
        data_domains_json TEXT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 团队成员
    """
    CREATE TABLE IF NOT EXISTS team_members (
        username VARCHAR(200) PRIMARY KEY,
        display_name VARCHAR(200) DEFAULT '',
        email VARCHAR(200) DEFAULT '',
        department VARCHAR(200) DEFAULT '',
        roles_json TEXT,
        is_active TINYINT(1) DEFAULT 1,
        joined_at DATETIME DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 数据源
    """
    CREATE TABLE IF NOT EXISTS datasources (
        name VARCHAR(200) PRIMARY KEY,
        type VARCHAR(50) NOT NULL,
        description TEXT,
        config_json TEXT,
        status VARCHAR(20) DEFAULT 'unknown',
        last_test DATETIME,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 报表
    """
    CREATE TABLE IF NOT EXISTS reports (
        report_id VARCHAR(50) PRIMARY KEY,
        name VARCHAR(200) NOT NULL,
        type VARCHAR(50) DEFAULT 'table',
        description TEXT,
        created_by VARCHAR(200) DEFAULT '',
        status VARCHAR(20) DEFAULT 'draft',
        config_json TEXT,
        data_json LONGTEXT,
        generated_at DATETIME,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 调度任务
    """
    CREATE TABLE IF NOT EXISTS schedules (
        schedule_id VARCHAR(50) PRIMARY KEY,
        name VARCHAR(200) NOT NULL,
        task_type VARCHAR(50) NOT NULL,
        interval_sec INT DEFAULT 60,
        description TEXT,
        created_by VARCHAR(200) DEFAULT '',
        status VARCHAR(20) DEFAULT 'stopped',
        config_json TEXT,
        last_run DATETIME,
        next_run DATETIME,
        run_count INT DEFAULT 0,
        last_status VARCHAR(20),
        last_error TEXT,
        logs_json LONGTEXT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 抽取映射
    """
    CREATE TABLE IF NOT EXISTS extract_mappings (
        id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(200) NOT NULL,
        datasource VARCHAR(200) NOT NULL,
        src_table VARCHAR(500) DEFAULT '',
        extract_sql TEXT,
        target_layer VARCHAR(20) DEFAULT 'ods',
        target_table VARCHAR(200) NOT NULL,
        description TEXT,
        last_status VARCHAR(20) DEFAULT 'pending',
        last_run DATETIME,
        last_rows INT DEFAULT 0,
        last_error TEXT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
]

# 默认角色初始化
DEFAULT_ROLES = [
    ("admin", "管理员", '["read","write","delete","admin","export"]', "[]", "[]", "{}"),
    ("developer", "开发者", '["read","write","export"]', "[]", "[]", "{}"),
    ("analyst", "数据分析师", '["read","export"]', "[]", "[]", "{}"),
    ("viewer", "只读用户", '["read"]', "[]", "[]", "{}"),
]


def init_database():
    """初始化所有表和默认数据"""
    with get_cursor() as (conn, cursor):
        for ddl in DDL_STATEMENTS:
            cursor.execute(ddl)
        # 插入默认角色 (如果不存在)
        for role in DEFAULT_ROLES:
            cursor.execute(
                "INSERT IGNORE INTO rbac_roles (name, description, permissions_json, allowed_tables_json, denied_tables_json, denied_columns_json) VALUES (%s,%s,%s,%s,%s,%s)",
                role,
            )
    logger.info("MySQL 数据库表初始化完成")


def test_connection() -> bool:
    """测试数据库连接"""
    try:
        conn = get_connection()
        conn.ping(reconnect=True)
        conn.close()
        return True
    except Exception:
        return False
