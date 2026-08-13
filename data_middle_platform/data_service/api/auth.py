"""
Token 管理 (JWT)
================
提供 Token 签发、验证、刷新功能。
"""

import time
import json
import hashlib
import hmac
import base64
from typing import Any, Dict, List, Optional

from data_middle_platform.common import get_logger, BaseModel


class TokenManager:
    """
    Token 管理器

    功能:
      - 签发 JWT Token
      - 验证 Token
      - 刷新 Token

    用法:
        tm = TokenManager()
        token = tm.create_token("alice", roles=["admin"])
        info = tm.verify_token(token)
    """

    def __init__(self, secret_key: str = "data_middle_platform_secret_2024",
                 expire_seconds: int = 86400):
        self._secret_key = secret_key
        self._expire_seconds = expire_seconds
        self.logger = get_logger("token_manager")

    def _make_signature(self, payload: str) -> str:
        """生成 HMAC 签名"""
        sig = hmac.new(
            self._secret_key.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).digest()
        return base64.urlsafe_b64encode(sig).decode("utf-8").rstrip("=")

    def _encode_payload(self, data: dict) -> str:
        """Base64 编码 payload"""
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("utf-8").rstrip("=")

    def _decode_payload(self, encoded: str) -> dict:
        """解码 payload"""
        # 补齐 padding
        padding = 4 - len(encoded) % 4
        if padding != 4:
            encoded += "=" * padding
        raw = base64.urlsafe_b64decode(encoded)
        return json.loads(raw)

    def create_token(self, username: str, roles: List[str] = None,
                     extra: Dict = None) -> str:
        """签发 Token"""
        now = time.time()
        payload = {
            "sub": username,
            "roles": roles or [],
            "iat": now,
            "exp": now + self._expire_seconds,
        }
        if extra:
            payload.update(extra)
        encoded = self._encode_payload(payload)
        signature = self._make_signature(encoded)
        token = f"{encoded}.{signature}"
        self.logger.info(f"签发 Token: {username}, expires={self._expire_seconds}s")
        return token

    def verify_token(self, token: str) -> Dict[str, Any]:
        """验证 Token，返回用户信息"""
        if not token or "." not in token:
            raise ValueError("无效的 Token 格式")
        parts = token.split(".", 1)
        encoded, signature = parts[0], parts[1]
        # 验证签名
        expected = self._make_signature(encoded)
        if signature != expected:
            raise ValueError("Token 签名无效")
        # 解码
        payload = self._decode_payload(encoded)
        # 检查过期
        if time.time() > payload.get("exp", 0):
            raise ValueError("Token 已过期")
        return {
            "username": payload.get("sub", ""),
            "roles": payload.get("roles", []),
        }

    def refresh_token(self, token: str) -> str:
        """刷新 Token"""
        info = self.verify_token(token)
        return self.create_token(info["username"], roles=info["roles"])
