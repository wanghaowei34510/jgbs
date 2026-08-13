"""
数据中台 - 主入口
=================
演示各模块的协同工作流程。
"""

import sys
import os
import pandas as pd

# 确保项目根目录在 sys.path 中
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data_middle_platform.config import PlatformConfig, get_config
from data_middle_platform.data_ingestion import (
    ConnectorRegistry, DatabaseConnector, FileConnector,
    ETLPipeline, ETLStep,
)
from data_middle_platform.storage_compute import DataWarehouse, DataLake, ComputeEngine
from data_middle_platform.governance_security import (
    MetadataManager, DataCatalog, DataLineage,
    AccessController, DataMasker, AuditLogger,
)
from data_middle_platform.data_service import DataAPIGateway, TokenManager, DataServiceCatalog
from data_middle_platform.organization import TeamManager, WorkflowEngine
from data_middle_platform.performance import CacheManager, PerformanceMonitor


def main():
    """数据中台全流程演示"""
    print("=" * 60)
    print("  监管报送 (Data Middle Platform) v1.0")
    print("=" * 60)

    # -----------------------------------------------------------------------
    # 0. 初始化配置
    # -----------------------------------------------------------------------
    config = get_config()
    print(f"\n[配置] 项目: {config.project_name}, 日志级别: {config.log_level}")

    # -----------------------------------------------------------------------
    # 1. 数据采集与接入
    # -----------------------------------------------------------------------
    print("\n" + "─" * 40)
    print("▶ 模块1: 数据采集与接入")
    print("─" * 40)

    # 创建文件连接器，生成示例数据
    registry = ConnectorRegistry()
    registry.register("file", FileConnector)
    file_conn = registry.create("file", "demo_source", {"base_path": "./demo_data", "file_type": "csv"})
    file_conn.connect()

    # 生成示例数据
    demo_df = pd.DataFrame({
        "id": range(1, 101),
        "name": [f"用户_{i}" for i in range(1, 101)],
        "email": [f"user{i}@example.com" for i in range(1, 101)],
        "phone": [f"138{i:08d}" for i in range(1, 101)],
        "department": ["技术部", "市场部", "财务部", "人事部"] * 25,
        "salary": [8000 + (i % 50) * 200 for i in range(100)],
        "age": [22 + (i % 30) for i in range(100)],
    })
    file_conn.write(demo_df, "raw_users.csv")
    print(f"  ✓ 生成示例数据: {len(demo_df)} 行")

    # ETL Pipeline
    pipeline = ETLPipeline("用户数据清洗")
    pipeline.add_transform("去重", ETLPipeline.deduplicate(subset=["id"]))
    pipeline.add_transform("过滤异常年龄", ETLPipeline.filter_rows(lambda df: df["age"] > 0))
    pipeline.add_transform("排序", ETLPipeline.sort_values(by="id"))

    source_df = file_conn.read(file_path="raw_users.csv")
    cleaned_df, result = pipeline.run(source_df)
    print(f"  ✓ ETL Pipeline [{result.pipeline_name}]: {result.status}, "
          f"{len(source_df)} → {len(cleaned_df)} 行")

    # -----------------------------------------------------------------------
    # 2. 数据存储与计算
    # -----------------------------------------------------------------------
    print("\n" + "─" * 40)
    print("▶ 模块2: 数据存储与计算")
    print("─" * 40)

    # 数据仓库
    dw = DataWarehouse("./demo_warehouse")
    dw.ingest("ods", "users", cleaned_df, description="原始用户数据")
    dw.ingest("dwd", "users", cleaned_df.dropna(subset=["id", "name"]),
              description="清洗后用户数据")
    print(f"  ✓ 数据仓库: ODS/DWD 层已写入")

    # 数据湖
    lake = DataLake("./demo_lake")
    asset_id = lake.store("user_snapshot", cleaned_df, tags=["user", "snapshot"])
    print(f"  ✓ 数据湖: 资产已存储 id={asset_id}")

    # 计算引擎
    engine = ComputeEngine()
    dept_stats = engine.aggregate(cleaned_df, group_by="department",
                                  agg_funcs={"salary": "mean", "id": "count"})
    print(f"  ✓ 聚合计算: 部门统计\n{dept_stats.to_string(index=False)}")

    # 数据质量检查
    report = engine.quality_check(cleaned_df, rules={
        "id": {"not_null": True, "unique": True},
        "age": {"min": 0, "max": 120},
    })
    print(f"  ✓ 质量检查: {len(report['violations'])} 个违规")

    # -----------------------------------------------------------------------
    # 3. 数据治理与安全
    # -----------------------------------------------------------------------
    print("\n" + "─" * 40)
    print("▶ 模块3: 数据治理与安全")
    print("─" * 40)

    # 元数据管理
    from data_middle_platform.governance_security.metadata.catalog import (
        TableMetadata, ColumnMeta,
    )
    meta_mgr = MetadataManager("./demo_metadata")
    meta = TableMetadata(
        database="demo", schema="public", table_name="users",
        description="用户基础信息表", owner="alice", layer="dwd",
        columns=[
            ColumnMeta(name="id", data_type="integer", is_primary_key=True),
            ColumnMeta(name="name", data_type="string"),
            ColumnMeta(name="email", data_type="string"),
            ColumnMeta(name="phone", data_type="string"),
            ColumnMeta(name="salary", data_type="integer"),
        ],
        tags=["user", "core"],
        row_count=len(cleaned_df),
    )
    meta_mgr.register(meta)
    print(f"  ✓ 元数据注册: demo.public.users")

    # 数据血缘
    lineage = DataLineage("./demo_metadata")
    lineage.add_edge("ods.raw_users", "dwd.clean_users", "etl", pipeline_name="用户数据清洗")
    lineage.add_edge("dwd.clean_users", "dws.dept_stats", "aggregate")
    upstream = lineage.trace_upstream("dws.dept_stats")
    print(f"  ✓ 数据血缘: dws.dept_stats 上游 {len(upstream)} 层")

    # 访问控制
    ac = AccessController("./demo_metadata")
    ac.create_user("alice", roles=["admin"], department="数据部")
    ac.create_user("bob", roles=["analyst"], department="业务部")
    can_read = ac.check_permission("alice", "read", "users")
    can_write = ac.check_permission("bob", "write", "users")
    print(f"  ✓ 权限检查: alice→read={can_read}, bob→write={can_write}")

    # 数据脱敏
    masker = DataMasker()
    masker.add_rule("phone", "mask_phone")
    masker.add_rule("email", "mask_email")
    masker.add_rule("name", "mask_name")
    masked_df = masker.mask(cleaned_df.head(5))
    print(f"  ✓ 数据脱敏: 前5行预览")
    print(masked_df[["name", "email", "phone"]].to_string(index=False))

    # 审计日志
    audit = AuditLogger("./demo_audit")
    audit.log("alice", "read", "dwd.users", detail="查询100行")
    audit.log("bob", "export", "dws.dept_stats", detail="导出部门统计")
    audit.flush()
    print(f"  ✓ 审计日志: 已记录")

    # -----------------------------------------------------------------------
    # 4. 数据服务化
    # -----------------------------------------------------------------------
    print("\n" + "─" * 40)
    print("▶ 模块4: 数据服务化")
    print("─" * 40)

    # Token 管理
    tm = TokenManager(secret="demo-secret-key")
    token = tm.create_token("alice", roles=["admin"])
    payload = tm.verify_token(token)
    print(f"  ✓ JWT Token: user={payload['sub']}, roles={payload['roles']}")

    # API 网关
    gateway = DataAPIGateway(token_manager=tm)
    routes = gateway.list_routes()
    print(f"  ✓ API 网关: {len(routes)} 个内置路由")

    # 数据服务目录
    svc_catalog = DataServiceCatalog()
    svc_catalog.register_api("user_query", "用户查询", "/api/v1/users",
                             owner="alice", tags=["user"])
    svc_catalog.register_api("dept_stats", "部门统计", "/api/v1/dept_stats",
                             owner="alice", tags=["report"])
    services = svc_catalog.search(keyword="用户")
    print(f"  ✓ 服务目录: 检索到 {len(services)} 个服务")

    # -----------------------------------------------------------------------
    # 5. 组织与团队
    # -----------------------------------------------------------------------
    print("\n" + "─" * 40)
    print("▶ 模块5: 组织与团队")
    print("─" * 40)

    team_mgr = TeamManager("./demo_metadata")
    team_mgr.register_member("alice", "Alice", "alice@example.com", "数据部", ["admin"])
    team_mgr.register_member("bob", "Bob", "bob@example.com", "业务部", ["analyst"])
    team_mgr.create_team("data_team", "数据团队", "alice",
                         data_domains=["user", "order", "product"])
    team_mgr.add_member("data_team", "bob", ["developer"])
    team = team_mgr.get_team("data_team")
    print(f"  ✓ 团队: {team.name}, 成员={team.members}")

    # 工作流
    wf = WorkflowEngine()
    task = wf.create_task("发布用户数据", "data_publish",
                          creator="bob", assignee="alice",
                          description="将用户数据发布到 ADS 层")
    wf.approve(task.task_id, approved_by="alice", comment="同意发布")
    wf.register_handler("data_publish", lambda t: {"published": True})
    result = wf.execute(task.task_id)
    print(f"  ✓ 工作流: 任务 {task.task_id} 执行结果={result}")

    # -----------------------------------------------------------------------
    # 6. 性能优化
    # -----------------------------------------------------------------------
    print("\n" + "─" * 40)
    print("▶ 模块6: 性能优化")
    print("─" * 40)

    # 缓存
    cache = CacheManager(max_memory_size=1000)
    cache.set("user:1", {"name": "Alice", "dept": "数据部"})
    cached = cache.get("user:1")
    print(f"  ✓ 缓存: 命中={cached is not None}, 统计={cache.stats}")

    # 性能监控
    monitor = PerformanceMonitor(slow_threshold=0.01)
    with monitor.track("demo_etl"):
        _ = cleaned_df.groupby("department").agg({"salary": "mean"})
    perf_report = monitor.report()
    print(f"  ✓ 性能监控: 慢操作数={perf_report['slow_query_count']}")
    print(f"    指标快照: {list(perf_report['metrics']['histograms'].keys())}")

    # -----------------------------------------------------------------------
    # 完成
    # -----------------------------------------------------------------------
    print("\n" + "=" * 60)
    print("  数据中台全流程演示完毕!")
    print("=" * 60)

    # 清理演示文件
    file_conn.disconnect()
    registry.disconnect_all()


if __name__ == "__main__":
    main()
