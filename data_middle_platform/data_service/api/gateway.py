"""
数据 API 网关
=============
统一的数据服务入口，提供 RESTful API 接口。
支持路由注册、认证鉴权、限流、请求日志。
"""

import time
import json
from typing import Any, Callable, Dict, List, Optional, Tuple
from dataclasses import dataclass, field
from collections import defaultdict
import pandas as pd

from data_middle_platform.common import get_logger, ServiceError, BaseModel
from .auth import TokenManager


@dataclass
class APIRoute(BaseModel):
    """API 路由定义"""
    method: str = "GET"          # GET / POST / PUT / DELETE
    path: str = ""
    handler: str = ""            # handler 函数名
    description: str = ""
    require_auth: bool = True
    rate_limit: int = 100        # 每分钟限制
    tags: List[str] = field(default_factory=list)


@dataclass
class APIResponse(BaseModel):
    """统一 API 响应格式"""
    code: int = 200
    message: str = "success"
    data: Any = None
    total: int = 0
    timestamp: str = ""


class RateLimiter:
    """简易限流器 (滑动窗口)"""

    def __init__(self):
        self._requests: Dict[str, List[float]] = defaultdict(list)

    def is_allowed(self, key: str, limit: int, window_sec: int = 60) -> bool:
        now = time.time()
        cutoff = now - window_sec
        self._requests[key] = [t for t in self._requests[key] if t > cutoff]
        if len(self._requests[key]) >= limit:
            return False
        self._requests[key].append(now)
        return True


class DataAPIGateway:
    """
    数据 API 网关

    功能:
      - 路由注册与管理
      - 请求认证 (JWT)
      - 接口限流
      - 统一响应格式
      - 请求日志

    用法:
        gateway = DataAPIGateway()
        gateway.register_route("GET", "/api/v1/users", handler="query_users")
        response = gateway.handle_request("GET", "/api/v1/users", token="...")
    """

    def __init__(self, token_manager: TokenManager = None,
                 rate_limit: int = 1000):
        self._routes: Dict[str, APIRoute] = {}
        self._handlers: Dict[str, Callable] = {}
        self._token_manager = token_manager or TokenManager()
        self._rate_limiter = RateLimiter()
        self._default_rate_limit = rate_limit
        self.logger = get_logger("api_gateway")
        self._register_builtin_routes()

    def _register_builtin_routes(self):
        """注册内置路由"""
        self.register_route("GET", "/health", handler="_health_check",
                            require_auth=False, description="健康检查")
        self.register_route("POST", "/auth/login", handler="_login",
                            require_auth=False, description="用户登录")
        self.register_route("POST", "/auth/refresh", handler="_refresh_token",
                            description="刷新 Token")

    # -----------------------------------------------------------------------
    # 路由管理
    # -----------------------------------------------------------------------
    def register_route(self, method: str, path: str, handler: str,
                       description: str = "", require_auth: bool = True,
                       rate_limit: int = 0) -> APIRoute:
        """注册 API 路由"""
        route = APIRoute(
            method=method.upper(),
            path=path,
            handler=handler,
            description=description,
            require_auth=require_auth,
            rate_limit=rate_limit or self._default_rate_limit,
        )
        key = f"{method.upper()} {path}"
        self._routes[key] = route
        self.logger.info(f"注册路由: {key} → {handler}")
        return route

    def register_handler(self, name: str, fn: Callable) -> None:
        """注册请求处理函数"""
        self._handlers[name] = fn
        self.logger.info(f"注册 Handler: {name}")

    # -----------------------------------------------------------------------
    # 请求处理
    # -----------------------------------------------------------------------
    def handle_request(self, method: str, path: str,
                       token: str = "", body: Dict = None,
                       client_ip: str = "") -> APIResponse:
        """
        处理 API 请求

        参数:
            method: HTTP 方法
            path: 请求路径
            token: JWT Token
            body: 请求体
            client_ip: 客户端 IP
        """
        start = time.time()
        key = f"{method.upper()} {path}"
        route = self._routes.get(key)

        if not route:
            return APIResponse(code=404, message=f"路由不存在: {key}",
                               timestamp=time.strftime("%Y-%m-%d %H:%M:%S"))

        # 认证
        user_info = {}
        if route.require_auth:
            try:
                user_info = self._token_manager.verify_token(token)
            except Exception as e:
                return APIResponse(code=401, message=f"认证失败: {e}",
                                   timestamp=time.strftime("%Y-%m-%d %H:%M:%S"))

        # 限流
        rate_key = f"{client_ip}:{path}"
        if not self._rate_limiter.is_allowed(rate_key, route.rate_limit):
            return APIResponse(code=429, message="请求过于频繁，请稍后重试",
                               timestamp=time.strftime("%Y-%m-%d %H:%M:%S"))

        # 路由分发
        handler_name = route.handler
        handler_fn = self._handlers.get(handler_name)
        if not handler_fn:
            # 尝试调用内置方法
            builtin = getattr(self, handler_name, None)
            if builtin and callable(builtin):
                handler_fn = builtin

        if not handler_fn:
            return APIResponse(code=500, message=f"Handler 未注册: {handler_name}",
                               timestamp=time.strftime("%Y-%m-%d %H:%M:%S"))

        try:
            result = handler_fn(body=body or {}, user=user_info)
            elapsed = time.time() - start
            self.logger.info(f"[{key}] {client_ip} → {result.code}, {elapsed:.3f}s")
            result.timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
            return result
        except Exception as e:
            self.logger.error(f"[{key}] 处理异常: {e}")
            return APIResponse(code=500, message=f"服务异常: {e}",
                               timestamp=time.strftime("%Y-%m-%d %H:%M:%S"))

    # -----------------------------------------------------------------------
    # 内置 Handler
    # -----------------------------------------------------------------------
    def _health_check(self, **kwargs) -> APIResponse:
        return APIResponse(code=200, data={"status": "healthy", "version": "1.0.0"})

    def _login(self, body: Dict = None, **kwargs) -> APIResponse:
        body = body or {}
        username = body.get("username", "")
        password = body.get("password", "")
        if not username:
            return APIResponse(code=400, message="缺少 username")
        # 简化: 直接签发 Token (生产环境应校验密码)
        token = self._token_manager.create_token(username, roles=body.get("roles", ["viewer"]))
        return APIResponse(code=200, data={"token": token, "username": username})

    def _refresh_token(self, token: str = "", **kwargs) -> APIResponse:
        try:
            new_token = self._token_manager.refresh_token(token)
            return APIResponse(code=200, data={"token": new_token})
        except Exception as e:
            return APIResponse(code=401, message=str(e))

    # -----------------------------------------------------------------------
    # 查询接口
    # -----------------------------------------------------------------------
    def list_routes(self) -> List[Dict]:
        """列出所有已注册路由"""
        return [r.to_dict() for r in self._routes.values()]
