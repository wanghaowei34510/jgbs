"""
数据服务目录
============
管理对外暴露的数据服务，支持服务注册、订阅、版本管理。
"""

import time
from typing import Any, Callable, Dict, List, Optional
from dataclasses import dataclass, field
from enum import Enum

from data_middle_platform.common import get_logger, BaseModel


class ServiceStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    DEPRECATED = "deprecated"


@dataclass
class DataAPI(BaseModel):
    """数据服务 API 定义"""
    api_id: str = ""
    name: str = ""
    version: str = "v1"
    description: str = ""
    endpoint: str = ""
    method: str = "GET"
    status: str = "active"
    tags: List[str] = field(default_factory=list)
    owner: str = ""
    rate_limit: int = 100
    created_at: str = ""
    updated_at: str = ""
    schema: Dict[str, Any] = field(default_factory=dict)  # 请求/响应 schema


@dataclass
class Subscription(BaseModel):
    """服务订阅"""
    subscriber: str = ""
    api_id: str = ""
    subscribed_at: str = ""
    is_active: bool = True


class DataServiceCatalog:
    """
    数据服务目录

    功能:
      - 注册/管理数据服务 API
      - 服务版本管理
      - 服务订阅
      - 服务检索

    用法:
        catalog = DataServiceCatalog()
        catalog.register_api("user_query", "用户查询", "/api/v1/users")
        services = catalog.search(keyword="用户")
    """

    def __init__(self):
        self._apis: Dict[str, DataAPI] = {}
        self._subscriptions: List[Subscription] = []
        self.logger = get_logger("service_catalog")

    def register_api(self, api_id: str, name: str, endpoint: str,
                     method: str = "GET", description: str = "",
                     version: str = "v1", owner: str = "",
                     tags: List[str] = None, rate_limit: int = 100,
                     schema: Dict = None) -> DataAPI:
        """注册数据服务 API"""
        api = DataAPI(
            api_id=api_id,
            name=name,
            version=version,
            description=description,
            endpoint=endpoint,
            method=method.upper(),
            status="active",
            tags=tags or [],
            owner=owner,
            rate_limit=rate_limit,
            created_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            updated_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            schema=schema or {},
        )
        self._apis[api_id] = api
        self.logger.info(f"注册数据服务: [{api_id}] {name} → {endpoint}")
        return api

    def subscribe(self, subscriber: str, api_id: str) -> Subscription:
        """订阅数据服务"""
        if api_id not in self._apis:
            raise ValueError(f"API 不存在: {api_id}")
        sub = Subscription(
            subscriber=subscriber,
            api_id=api_id,
            subscribed_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        )
        self._subscriptions.append(sub)
        self.logger.info(f"订阅: {subscriber} → {api_id}")
        return sub

    def unsubscribe(self, subscriber: str, api_id: str) -> bool:
        """取消订阅"""
        for sub in self._subscriptions:
            if sub.subscriber == subscriber and sub.api_id == api_id:
                sub.is_active = False
                return True
        return False

    def search(self, keyword: str = "", tags: List[str] = None,
               status: str = "active") -> List[DataAPI]:
        """搜索数据服务"""
        results = []
        for api in self._apis.values():
            if status and api.status != status:
                continue
            if keyword and keyword.lower() not in api.name.lower() and \
               keyword.lower() not in api.description.lower():
                continue
            if tags and not set(tags).intersection(set(api.tags)):
                continue
            results.append(api)
        return results

    def get_api(self, api_id: str) -> Optional[DataAPI]:
        return self._apis.get(api_id)

    def list_all(self) -> List[DataAPI]:
        return list(self._apis.values())

    def deprecate(self, api_id: str) -> None:
        """标记 API 为废弃"""
        if api_id in self._apis:
            self._apis[api_id].status = "deprecated"
            self._apis[api_id].updated_at = time.strftime("%Y-%m-%d %H:%M:%S")
            self.logger.info(f"API 已废弃: {api_id}")
