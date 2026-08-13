"""
消息队列连接器 (Kafka)
======================
支持 Kafka 消息的读取与发送，实现实时数据接入。
"""

import json
from typing import Any, Dict, Iterator, List, Optional

import pandas as pd

from .base import BaseConnector
from data_middle_platform.common import get_logger, DataSourceError


class KafkaConnector(BaseConnector):
    """
    Kafka 消息队列连接器

    配置示例:
        config = {
            "bootstrap_servers": "localhost:9092",
            "group_id": "data_platform_group",
            "auto_offset_reset": "earliest",
            "topics": ["topic_a", "topic_b"],
        }
    """

    def __init__(self, name: str, config: Dict[str, Any]):
        super().__init__(name, config)
        self._consumer = None
        self._producer = None
        self._bootstrap_servers = config.get("bootstrap_servers", "localhost:9092")

    def connect(self) -> bool:
        try:
            from kafka import KafkaProducer
            self._producer = KafkaProducer(
                bootstrap_servers=self._bootstrap_servers,
                value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
            )
            self._connected = True
            self.logger.info(f"Kafka 连接器 [{self.name}] Producer 已连接: {self._bootstrap_servers}")
            return True
        except Exception as e:
            self.logger.error(f"Kafka 连接器 [{self.name}] 连接失败: {e}")
            raise DataSourceError(f"Kafka 连接失败: {e}") from e

    def connect_consumer(self) -> None:
        try:
            from kafka import KafkaConsumer
            group_id = self.config.get("group_id", "default_group")
            auto_offset = self.config.get("auto_offset_reset", "earliest")
            topics = self.config.get("topics", [])
            self._consumer = KafkaConsumer(
                *topics,
                bootstrap_servers=self._bootstrap_servers,
                group_id=group_id,
                auto_offset_reset=auto_offset,
                value_deserializer=lambda v: json.loads(v.decode("utf-8")),
            )
            self.logger.info(f"Kafka 连接器 [{self.name}] Consumer 已连接, topics={topics}")
        except Exception as e:
            self.logger.error(f"Kafka Consumer 连接失败: {e}")
            raise DataSourceError(f"Kafka Consumer 连接失败: {e}") from e

    def disconnect(self) -> None:
        if self._consumer:
            self._consumer.close()
        if self._producer:
            self._producer.flush()
        self._connected = False
        self.logger.info(f"Kafka 连接器 [{self.name}] 已断开")

    def read(self, topic: str = None, max_messages: int = 100,
             timeout_ms: int = 5000, **kwargs) -> pd.DataFrame:
        if not self._consumer:
            self.connect_consumer()
        records = []
        count = 0
        try:
            for msg in self._consumer:
                if topic and msg.topic != topic:
                    continue
                record = {
                    "topic": msg.topic,
                    "partition": msg.partition,
                    "offset": msg.offset,
                    "key": msg.key.decode("utf-8") if msg.key else None,
                    "value": msg.value,
                    "timestamp": msg.timestamp,
                }
                records.append(record)
                count += 1
                if count >= max_messages:
                    break
        except Exception as e:
            self.logger.error(f"Kafka 读取失败: {e}")
        df = pd.DataFrame(records)
        self._records_read += len(df)
        return df

    def write(self, df: pd.DataFrame, topic: str, **kwargs) -> int:
        if not self._connected:
            raise DataSourceError("未连接")
        written = 0
        for _, row in df.iterrows():
            self._producer.send(topic, value=row.to_dict())
            written += 1
        self._producer.flush()
        self._records_written += written
        self.logger.info(f"[{self.name}] 发送 {written} 条到 {topic}")
        return written

    def publish(self, topic: str, message: dict) -> None:
        if not self._connected:
            raise DataSourceError("未连接")
        self._producer.send(topic, value=message)
        self._producer.flush()
