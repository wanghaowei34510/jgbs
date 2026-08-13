"""
REST API 连接器
===============
支持从 REST API 获取数据，包含认证、分页、限流等功能。
"""

from typing import Any, Dict, List, Optional

import pandas as pd
import time

from .base import BaseConnector
from data_middle_platform.common import get_logger, retry, DataSourceError


class APIConnector(BaseConnector):
    """
    REST API 数据连接器

    配置示例:
        config = {
            "base_url": "https://api.example.com",
            "api_key": "your-api-key",
            "timeout": 30,
            "retry_count": 3,
            "headers": {"Content-Type": "application/json"},
        }
    """

    def __init__(self, name: str, config: Dict[str, Any]):
        super().__init__(name, config)
        self._session = None
        self._base_url = config.get("base_url", "")
        self._timeout = config.get("timeout", 30)
        self._rate_limit_delay = config.get("rate_limit_delay", 0)

    @retry(max_retries=3)
    def connect(self) -> bool:
        import requests
        self._session = requests.Session()
        api_key = self.config.get("api_key", "")
        custom_headers = self.config.get("headers", {})
        if api_key:
            self._session.headers.update({"Authorization": f"Bearer {api_key}"})
        if custom_headers:
            self._session.headers.update(custom_headers)
        self._connected = True
        self.logger.info(f"API 连接器 [{self.name}] 已连接: {self._base_url}")
        return True

    def disconnect(self) -> None:
        if self._session:
            self._session.close()
        self._connected = False
        self.logger.info(f"API 连接器 [{self.name}] 已断开")

    @retry(max_retries=3)
    def read(self, endpoint: str = "", url: str = None, params: dict = None,
             data_key: str = None, paginate: bool = False,
             page_param: str = "page", page_size_param: str = "page_size",
             page_size: int = 100, max_pages: int = 10, **kwargs) -> pd.DataFrame:
        if not self._connected:
            raise DataSourceError("未连接")
        target_url = url or f"{self._base_url}/{endpoint.lstrip('/')}"
        all_data = []
        page = 1

        while True:
            req_params = dict(params or {})
            if paginate:
                req_params[page_param] = page
                req_params[page_size_param] = page_size

            resp = self._session.get(target_url, params=req_params, timeout=self._timeout)
            resp.raise_for_status()
            data = resp.json()

            if data_key and isinstance(data, dict):
                data = data.get(data_key, [])
            if isinstance(data, list):
                all_data.extend(data)
            else:
                all_data.append(data)

            if not paginate or len(data) < page_size or page >= max_pages:
                break
            page += 1
            if self._rate_limit_delay:
                time.sleep(self._rate_limit_delay)

        df = pd.DataFrame(all_data)
        self._records_read += len(df)
        return df

    def write(self, df: pd.DataFrame, endpoint: str = "", method: str = "POST",
              **kwargs) -> int:
        if not self._connected:
            raise DataSourceError("未连接")
        url = f"{self._base_url}/{endpoint.lstrip('/')}"
        records = df.to_dict(orient="records")
        written = 0
        for record in records:
            resp = self._session.request(method, url, json=record, timeout=self._timeout)
            resp.raise_for_status()
            written += 1
            if self._rate_limit_delay:
                time.sleep(self._rate_limit_delay)
        self._records_written += written
        self.logger.info(f"[{self.name}] 写入 {written} 条到 {endpoint}")
        return written
