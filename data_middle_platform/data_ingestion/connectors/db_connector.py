"""
数据库连接器
============
支持 MySQL / PostgreSQL / SQLite，基于 SQLAlchemy 连接池。
"""

from typing import Any, Dict, Optional

import pandas as pd

from .base import BaseConnector
from data_middle_platform.common import get_logger, retry, DataSourceError


class DatabaseConnector(BaseConnector):
    """
    关系型数据库连接器

    配置示例:
        config = {
            "driver": "sqlite",       # mysql / postgresql / sqlite
            "host": "localhost",
            "port": 3306,
            "user": "root",
            "password": "",
            "database": "test.db",
            "pool_size": 5,
        }
    """

    def __init__(self, name: str, config: Dict[str, Any]):
        super().__init__(name, config)
        self._engine = None
        self._connection = None

    @retry(max_retries=3)
    def connect(self) -> bool:
        from sqlalchemy import create_engine
        driver = self.config.get("driver", "sqlite")
        user = self.config.get("user", "")
        password = self.config.get("password", "")
        host = self.config.get("host", "localhost")
        port = self.config.get("port", "3306")
        database = self.config.get("database", "")
        pool_size = self.config.get("pool_size", 5)

        if driver == "sqlite":
            url = f"sqlite:///{database}"
        elif driver == "mysql":
            url = f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}?charset=utf8mb4"
        elif driver == "postgresql":
            url = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{database}"
        else:
            url = f"{driver}://{user}:{password}@{host}:{port}/{database}"

        try:
            self._engine = create_engine(url, pool_size=pool_size if driver != "sqlite" else None,
                                         pool_pre_ping=True)
            self._connection = self._engine.connect()
            self._connected = True
            self.logger.info(f"数据库连接器 [{self.name}] 连接成功: {driver}://{host}:{port}/{database}")
            return True
        except Exception as e:
            self.logger.error(f"数据库连接器 [{self.name}] 连接失败: {e}")
            raise DataSourceError(f"连接失败: {e}") from e

    def disconnect(self) -> None:
        if self._connection:
            self._connection.close()
        if self._engine:
            self._engine.dispose()
        self._connected = False
        self.logger.info(f"数据库连接器 [{self.name}] 已断开")

    def read(self, query: str = None, table: str = None, **kwargs) -> pd.DataFrame:
        if not self._connected:
            raise DataSourceError("未连接")
        try:
            if query:
                df = pd.read_sql(query, self._connection)
            elif table:
                df = pd.read_sql(f"SELECT * FROM {table}", self._connection)
            else:
                raise ValueError("必须指定 query 或 table")
            self._records_read += len(df)
            self.logger.info(f"[{self.name}] 读取 {len(df)} 行")
            return df
        except Exception as e:
            self.logger.error(f"[{self.name}] 读取失败: {e}")
            raise DataSourceError(f"读取失败: {e}") from e

    def write(self, df: pd.DataFrame, table: str, if_exists: str = "append",
              **kwargs) -> int:
        if not self._connected:
            raise DataSourceError("未连接")
        if df.empty:
            raise ValueError("DataFrame 为空")
        try:
            rows = len(df)
            written = df.to_sql(table, self._connection, if_exists=if_exists, index=False)
            self._records_written += rows
            self.logger.info(f"[{self.name}] 写入 {rows} 行到 {table}")
            return rows
        except Exception as e:
            self.logger.error(f"[{self.name}] 写入失败: {e}")
            raise DataSourceError(f"写入失败: {e}") from e

    def execute(self, sql: str, params: tuple = None) -> Any:
        if not self._connected:
            raise DataSourceError("未连接")
        from sqlalchemy import text
        with self._connection.begin() as txn:
            result = self._connection.execute(text(sql), params or {})
            return result
