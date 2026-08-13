"""
数据采集与接入 (Data Ingestion)
===============================
提供数据源的统一连接管理，支持:
  - 数据库连接器 (MySQL / PostgreSQL / SQLite)
  - REST API 连接器
  - 文件连接器 (CSV / Excel / JSON / Parquet)
  - 消息队列连接器 (Kafka)
  - ETL Pipeline 管理
"""

from data_middle_platform.data_ingestion.connectors.base import BaseConnector, ConnectorRegistry
from data_middle_platform.data_ingestion.connectors.db_connector import DatabaseConnector
from data_middle_platform.data_ingestion.connectors.api_connector import APIConnector
from data_middle_platform.data_ingestion.connectors.file_connector import FileConnector
from data_middle_platform.data_ingestion.connectors.mq_connector import KafkaConnector
from data_middle_platform.data_ingestion.pipelines.etl import ETLPipeline, ETLStep

__all__ = [
    "BaseConnector", "ConnectorRegistry",
    "DatabaseConnector", "APIConnector", "FileConnector", "KafkaConnector",
    "ETLPipeline", "ETLStep",
]
