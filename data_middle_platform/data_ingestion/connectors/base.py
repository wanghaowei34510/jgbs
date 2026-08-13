"""
基础连接器与注册表
====================
数据源连接器基类 BaseConnector，通过 ConnectorRegistry 统一管理。
"""

import abc
from typing import Any, Dict, Iterator, List, Optional, Type
from dataclasses import dataclass, field

import pandas as pd

from data_middle_platform.common import get_logger


@dataclass
class ConnectorStatus:
    """连接器状态"""
    name: str
    connector_type: str
    is_connected: bool = False
    records_read: int = 0
    records_written: int = 0
    last_error: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)


class BaseConnector(abc.ABC):
    """
    数据源连接器基类

    所有连接器必须实现:
      - connect()    : 建立连接
      - disconnect() : 断开连接
      - read()       : 读取数据 → DataFrame
      - write()      : 写入数据 → DataFrame
      - health_check(): 健康检查
    """

    def __init__(self, name: str, config: Dict[str, Any]):
        self.name = name
        self.config = config
        self._connected = False
        self._records_read = 0
        self._records_written = 0
        self.logger = get_logger(f"connector.{name}")

    @property
    def is_connected(self) -> bool:
        return self._connected

    @abc.abstractmethod
    def connect(self) -> bool:
        pass

    @abc.abstractmethod
    def disconnect(self) -> None:
        pass

    @abc.abstractmethod
    def read(self, **kwargs) -> pd.DataFrame:
        pass

    @abc.abstractmethod
    def write(self, df: pd.DataFrame, **kwargs) -> int:
        pass

    def health_check(self) -> ConnectorStatus:
        return ConnectorStatus(
            name=self.name,
            connector_type=self.__class__.__name__,
            is_connected=self._connected,
            records_read=self._records_read,
            records_written=self._records_written,
        )

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disconnect()


class ConnectorRegistry:
    """
    连接器注册表

    用法:
        registry = ConnectorRegistry()
        registry.register("database", DatabaseConnector)
        connector = registry.create("database", name="my_db", config={...})
    """

    def __init__(self):
        self._registry: Dict[str, Type[BaseConnector]] = {}
        self._instances: Dict[str, BaseConnector] = {}
        self.logger = get_logger("connector_registry")

    def register(self, connector_type: str, connector_class: Type[BaseConnector]) -> None:
        self._registry[connector_type] = connector_class
        self.logger.info(f"注册连接器: {connector_type} → {connector_class.__name__}")

    def create(self, connector_type: str, name: str, config: Dict[str, Any]) -> BaseConnector:
        if connector_type not in self._registry:
            raise KeyError(f"未知的连接器类型: {connector_type}")
        connector = self._registry[connector_type](name=name, config=config)
        self._instances[name] = connector
        return connector

    def get(self, name: str) -> Optional[BaseConnector]:
        return self._instances.get(name)

    def list_types(self) -> List[str]:
        return list(self._registry.keys())

    def list_instances(self) -> Dict[str, ConnectorStatus]:
        return {name: conn.health_check() for name, conn in self._instances.items()}

    def disconnect_all(self) -> None:
        for name, conn in self._instances.items():
            try:
                conn.disconnect()
            except Exception as e:
                self.logger.error(f"断开连接器 [{name}] 失败: {e}")
        self._instances.clear()
