"""
数据脱敏
========
提供字段级数据脱敏处理，支持多种脱敏策略。
"""

import re
import hashlib
from typing import Any, Callable, Dict, List, Optional

import pandas as pd

from data_middle_platform.common import get_logger


class DataMasker:
    """
    数据脱敏器

    内置脱敏策略:
      - mask_all      : 全部隐藏 (***)
      - mask_phone    : 手机号脱敏 (138****1234)
      - mask_email    : 邮箱脱敏 (a***@example.com)
      - mask_id_card  : 身份证脱敏 (110***********1234)
      - mask_name     : 姓名脱敏 (张*)
      - hash_value    : 哈希脱敏 (不可逆)
      - custom        : 自定义脱敏函数

    用法:
        masker = DataMasker()
        masker.add_rule("phone", "mask_phone")
        masker.add_rule("email", "mask_email")
        result_df = masker.mask(df)
    """

    STRATEGIES: Dict[str, Callable] = {}

    def __init__(self):
        self._rules: Dict[str, str] = {}
        self._custom_fns: Dict[str, Callable] = {}
        self.logger = get_logger("data_masker")
        self._register_defaults()

    def _register_defaults(self):
        self.STRATEGIES["mask_all"] = lambda v: "***"
        self.STRATEGIES["mask_phone"] = self._mask_phone
        self.STRATEGIES["mask_email"] = self._mask_email
        self.STRATEGIES["mask_id_card"] = self._mask_id_card
        self.STRATEGIES["mask_name"] = self._mask_name
        self.STRATEGIES["hash_value"] = self._hash_value

    @staticmethod
    def _mask_phone(value: str) -> str:
        if len(value) >= 7:
            return value[:3] + "****" + value[-4:]
        return "***"

    @staticmethod
    def _mask_email(value: str) -> str:
        parts = value.split("@")
        local = parts[0]
        domain = parts[1] if len(parts) > 1 else ""
        if len(local) > 1:
            return local[0] + "***" + "@" + domain
        return "***@" + domain

    @staticmethod
    def _mask_id_card(value: str) -> str:
        if len(value) >= 8:
            return value[:3] + "*" * (len(value) - 7) + value[-4:]
        return "***"

    @staticmethod
    def _mask_name(value: str) -> str:
        if len(value) >= 2:
            return value[0] + "*" * (len(value) - 1)
        return "*"

    @staticmethod
    def _hash_value(value: str) -> str:
        return hashlib.sha256(str(value).encode()).hexdigest()

    def add_rule(self, column: str, strategy: str) -> None:
        self._rules[column] = strategy

    def register_custom(self, name: str, fn: Callable) -> None:
        self.STRATEGIES[name] = fn

    def remove_rule(self, column: str) -> None:
        self._rules.pop(column, None)

    def mask(self, df: pd.DataFrame) -> pd.DataFrame:
        result = df.copy()
        for col, strategy_name in self._rules.items():
            if col not in result.columns:
                self.logger.warning(f"列不存在: {col}")
                continue
            strategy_fn = self.STRATEGIES.get(strategy_name)
            if not strategy_fn:
                self.logger.error(f"未知脱敏策略: {strategy_name}")
                continue
            result[col] = result[col].astype(str).apply(strategy_fn)
        self.logger.info(f"脱敏处理: {len(self._rules)} 个字段, {len(result)} 行")
        return result

    def mask_value(self, column: str, value: str) -> str:
        strategy_name = self._rules.get(column)
        if not strategy_name:
            return str(value)
        fn = self.STRATEGIES.get(strategy_name)
        return fn(str(value)) if fn else str(value)

    def list_rules(self) -> Dict[str, str]:
        return dict(self._rules)
