"""
数据中台 - 交互式应用程序
========================
提供命令行交互界面，支持数据中台各模块的操作。

运行方式:
    python app.py
"""

import sys
import os
import json
import pandas as pd

# 将项目根目录(包含 data_middle_platform 包的目录)加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data_middle_platform.config import get_config
from data_middle_platform.data_ingestion import (
    ConnectorRegistry, FileConnector, DatabaseConnector,
    ETLPipeline, ETLStep,
)
from data_middle_platform.storage_compute import DataWarehouse, DataLake, ComputeEngine
from data_middle_platform.governance_security import (
    MetadataManager, DataLineage,
    AccessController, DataMasker, AuditLogger,
)
from data_middle_platform.governance_security.metadata.catalog import TableMetadata, ColumnMeta
from data_middle_platform.data_service import DataAPIGateway, TokenManager, DataServiceCatalog
from data_middle_platform.organization import TeamManager, WorkflowEngine
from data_middle_platform.performance import CacheManager, PerformanceMonitor


# ===========================================================================
# 应用状态 (全局单例)
# ===========================================================================
class AppState:
    """应用全局状态"""
    def __init__(self):
        self.config = get_config()
        self.dw = None
        self.lake = None
        self.engine = None
        self.cache = None
        self.monitor = None
        self.ac = None
        self.masker = None
        self.audit = None
        self.meta_mgr = None
        self.lineage = None
        self.team_mgr = None
        self.workflow = None
        self.token_mgr = None
        self.gateway = None
        self.svc_catalog = None
        self.current_df = None          # 当前加载的 DataFrame
        self._initialized = False

    def init(self, workspace: str = "./workspace"):
        """初始化所有模块"""
        if self._initialized:
            return
        os.makedirs(workspace, exist_ok=True)
        self.dw = DataWarehouse(os.path.join(workspace, "warehouse"))
        self.lake = DataLake(os.path.join(workspace, "lake"))
        self.engine = ComputeEngine()
        self.cache = CacheManager()
        self.monitor = PerformanceMonitor()
        self.ac = AccessController(os.path.join(workspace, "metadata"))
        self.masker = DataMasker()
        self.audit = AuditLogger(os.path.join(workspace, "audit"))
        self.meta_mgr = MetadataManager(os.path.join(workspace, "metadata"))
        self.lineage = DataLineage(os.path.join(workspace, "metadata"))
        self.team_mgr = TeamManager(os.path.join(workspace, "metadata"))
        self.workflow = WorkflowEngine()
        self.token_mgr = TokenManager()
        self.gateway = DataAPIGateway(token_manager=self.token_mgr)
        self.svc_catalog = DataServiceCatalog()
        self._initialized = True


# 全局状态
state = AppState()


# ===========================================================================
# 工具函数
# ===========================================================================
def clear_screen():
    os.system("cls" if os.name == "nt" else "clear")


def pause(msg="按 Enter 继续..."):
    input(f"\n{msg}")


def print_table(df: pd.DataFrame, max_rows: int = 20):
    """格式化打印 DataFrame"""
    if df.empty:
        print("  (空表)")
        return
    print(df.head(max_rows).to_string(index=True))
    if len(df) > max_rows:
        print(f"  ... 共 {len(df)} 行 (仅显示前 {max_rows} 行)")


def print_separator():
    print("─" * 56)


def print_header(title: str):
    print(f"\n{'═' * 56}")
    print(f"  {title}")
    print(f"{'═' * 56}")


def get_input(prompt: str, default: str = "") -> str:
    """带默认值的输入"""
    if default:
        val = input(f"  {prompt} [{default}]: ").strip()
        return val if val else default
    return input(f"  {prompt}: ").strip()


# ===========================================================================
# 模块 1: 数据采集
# ===========================================================================
def menu_ingestion():
    """数据采集与接入"""
    print_header("数据采集与接入")
    print("""
  [1] 从 CSV/Excel 文件导入数据
  [2] 生成示例数据
  [3] 运行 ETL Pipeline 清洗
  [4] 查看当前数据预览
  [5] 导出数据到文件
  [0] 返回主菜单
""")
    choice = input("  请选择: ").strip()

    if choice == "1":
        _ingest_from_file()
    elif choice == "2":
        _generate_sample_data()
    elif choice == "3":
        _run_etl()
    elif choice == "4":
        _preview_data()
    elif choice == "5":
        _export_data()


def _ingest_from_file():
    """从文件导入"""
    file_path = get_input("文件路径", "sample_data.csv")
    if not os.path.exists(file_path):
        print(f"  ✗ 文件不存在: {file_path}")
        return
    try:
        if file_path.endswith(".csv"):
            df = pd.read_csv(file_path, encoding="utf-8")
        elif file_path.endswith((".xlsx", ".xls")):
            sheet = get_input("Sheet名称 (0=第一个)", "0")
            sheet = int(sheet) if sheet.isdigit() else sheet
            df = pd.read_excel(file_path, sheet_name=sheet)
        elif file_path.endswith(".json"):
            df = pd.read_json(file_path)
        elif file_path.endswith(".parquet"):
            df = pd.read_parquet(file_path)
        else:
            print("  ✗ 不支持的文件格式 (仅支持 csv/xlsx/json/parquet)")
            return
        state.current_df = df
        print(f"  ✓ 导入成功: {len(df)} 行 × {len(df.columns)} 列")
        print(f"  列: {list(df.columns)}")
    except Exception as e:
        print(f"  ✗ 导入失败: {e}")


def _generate_sample_data():
    """生成示例数据"""
    rows = int(get_input("数据行数", "100"))
    state.current_df = pd.DataFrame({
        "id": range(1, rows + 1),
        "name": [f"用户_{i}" for i in range(1, rows + 1)],
        "email": [f"user{i}@example.com" for i in range(1, rows + 1)],
        "phone": [f"138{i:08d}" for i in range(1, rows + 1)],
        "department": ["技术部", "市场部", "财务部", "人事部"] * (rows // 4 + 1),
        "salary": [8000 + (i % 50) * 200 for i in range(1, rows + 1)],
        "age": [22 + (i % 30) for i in range(1, rows + 1)],
    })
    print(f"  ✓ 已生成 {rows} 行示例数据")


def _run_etl():
    """运行 ETL"""
    if state.current_df is None:
        print("  ✗ 请先导入或生成数据")
        return

    df = state.current_df.copy()
    before = len(df)

    pipeline = ETLPipeline("交互式清洗")
    steps = []

    # 让用户选择清洗步骤
    if input("  [1] 去重? (y/n): ").strip().lower() == "y":
        pipeline.add_transform("去重", ETLPipeline.deduplicate())
        steps.append("去重")

    null_cols = input("  [2] 去空值的列 (逗号分隔, 留空跳过): ").strip()
    if null_cols:
        cols = [c.strip() for c in null_cols.split(",")]
        pipeline.add_transform("去空值", ETLPipeline.filter_nulls(subset=cols))
        steps.append("去空值")

    min_age = input("  [3] 最小年龄过滤 (留空跳过): ").strip()
    if min_age and "age" in df.columns:
        age_val = int(min_age)
        pipeline.add_transform("年龄过滤", ETLPipeline.filter_rows(lambda d: d["age"] >= age_val))
        steps.append("年龄过滤")

    if not steps:
        print("  ✗ 未选择任何清洗步骤")
        return

    result_df, report = pipeline.run(df)
    state.current_df = result_df
    print(f"  ✓ 清洗完成: {before} → {len(result_df)} 行")
    for sr in report.step_results:
        print(f"    - {sr.step_name}: {sr.rows_in} → {sr.rows_out}")


def _preview_data():
    """预览数据"""
    if state.current_df is None:
        print("  ✗ 暂无数据")
        return
    print(f"\n  数据形状: {state.current_df.shape}")
    print(f"  数据类型:\n{state.current_df.dtypes}")
    print("\n  数据预览:")
    print_table(state.current_df)


def _export_data():
    """导出数据"""
    if state.current_df is None:
        print("  ✗ 暂无数据")
        return
    path = get_input("导出路径", "output.csv")
    fmt = path.rsplit(".", 1)[-1].lower() if "." in path else "csv"
    try:
        if fmt == "csv":
            state.current_df.to_csv(path, index=False, encoding="utf-8")
        elif fmt in ("xlsx", "xls"):
            state.current_df.to_excel(path, index=False)
        elif fmt == "parquet":
            state.current_df.to_parquet(path, index=False)
        elif fmt == "json":
            state.current_df.to_json(path, orient="records", force_ascii=False, indent=2)
        print(f"  ✓ 已导出到: {path}")
    except Exception as e:
        print(f"  ✗ 导出失败: {e}")


# ===========================================================================
# 模块 2: 数据存储与计算
# ===========================================================================
def menu_storage():
    """数据存储与计算"""
    print_header("数据存储与计算")
    print("""
  [1] 写入数据仓库 (指定层)
  [2] 读取数据仓库
  [3] 层间流转 (ODS→DWD→DWS→ADS)
  [4] 聚合计算
  [5] 数据质量检查
  [6] 列出所有表
  [0] 返回主菜单
""")
    choice = input("  请选择: ").strip()

    if choice == "1":
        _write_to_warehouse()
    elif choice == "2":
        _read_from_warehouse()
    elif choice == "3":
        _promote_layer()
    elif choice == "4":
        _aggregate()
    elif choice == "5":
        _quality_check()
    elif choice == "6":
        _list_tables()


def _write_to_warehouse():
    """写入数据仓库"""
    if state.current_df is None:
        print("  ✗ 请先加载数据 (模块1)")
        return
    layer = get_input("目标层 (ods/dwd/dws/ads)", "ods")
    table = get_input("表名", "my_table")
    desc = get_input("表描述", "")
    try:
        rows = state.dw.ingest(layer, table, state.current_df, description=desc)
        print(f"  ✓ 写入 [{layer}.{table}]: {rows} 行")
    except Exception as e:
        print(f"  ✗ 写入失败: {e}")


def _read_from_warehouse():
    """读取数据仓库"""
    layer = get_input("数据层", "ods")
    table = get_input("表名", "my_table")
    try:
        df = state.dw.read(layer, table)
        state.current_df = df
        print(f"  ✓ 读取 [{layer}.{table}]: {len(df)} 行")
        print_table(df)
    except Exception as e:
        print(f"  ✗ 读取失败: {e}")


def _promote_layer():
    """层间流转"""
    layer = get_input("源层", "ods")
    table = get_input("表名", "my_table")
    try:
        df = state.dw.promote(layer, table)
        state.current_df = df
        print(f"  ✓ 流转完成: {layer}.{table} → 下一层, {len(df)} 行")
    except Exception as e:
        print(f"  ✗ 流转失败: {e}")


def _aggregate():
    """聚合计算"""
    if state.current_df is None:
        print("  ✗ 请先加载数据")
        return
    group_by = get_input("分组字段 (逗号分隔)", "")
    if not group_by:
        return
    groups = [g.strip() for g in group_by.split(",")]
    agg_col = get_input("聚合列", "")
    agg_fn = get_input("聚合函数 (sum/mean/count/max/min)", "mean")
    if agg_col not in state.current_df.columns:
        print(f"  ✗ 列 {agg_col} 不存在")
        return
    try:
        result = state.engine.aggregate(state.current_df, group_by=groups,
                                        agg_funcs={agg_col: agg_fn})
        print(f"  ✓ 聚合结果:")
        print_table(result)
    except Exception as e:
        print(f"  ✗ 聚合失败: {e}")


def _quality_check():
    """数据质量检查"""
    if state.current_df is None:
        print("  ✗ 请先加载数据")
        return
    report = state.engine.quality_check(state.current_df)
    print(f"  总行数: {report['total_rows']}")
    print(f"  总列数: {report['total_columns']}")
    print(f"  重复行: {report['duplicated_rows']}")
    print(f"  空值统计:")
    for col, count in report["null_summary"].items():
        if count > 0:
            print(f"    {col}: {count} 个空值")
    if report["violations"]:
        print(f"  违规:")
        for v in report["violations"]:
            print(f"    ⚠ {v}")
    else:
        print(f"  ✓ 无违规")


def _list_tables():
    """列出表"""
    tables = state.dw.list_tables()
    if not tables:
        print("  (暂无表)")
        return
    for t in tables:
        print(f"  [{t.layer}] {t.name}: {t.row_count} 行, {t.size_bytes} bytes")


# ===========================================================================
# 模块 3: 数据治理与安全
# ===========================================================================
def menu_governance():
    """数据治理与安全"""
    print_header("数据治理与安全")
    print("""
  [1] 注册表元数据
  [2] 搜索数据目录
  [3] 添加数据血缘
  [4] 追溯数据血缘
  [5] 用户权限管理
  [6] 数据脱敏
  [7] 查看审计日志
  [0] 返回主菜单
""")
    choice = input("  请选择: ").strip()

    if choice == "1":
        _register_metadata()
    elif choice == "2":
        _search_catalog()
    elif choice == "3":
        _add_lineage()
    elif choice == "4":
        _trace_lineage()
    elif choice == "5":
        _manage_permissions()
    elif choice == "6":
        _mask_data()
    elif choice == "7":
        _view_audit()


def _register_metadata():
    """注册元数据"""
    db = get_input("数据库名", "default")
    schema = get_input("Schema", "public")
    table = get_input("表名", "")
    desc = get_input("描述", "")
    owner = get_input("负责人", "")
    layer = get_input("数据层", "dwd")
    cols_str = get_input("列名 (逗号分隔)", "")
    columns = []
    if cols_str:
        for c in cols_str.split(","):
            columns.append(ColumnMeta(name=c.strip(), data_type="string"))

    meta = TableMetadata(
        database=db, schema=schema, table_name=table,
        description=desc, owner=owner, layer=layer,
        columns=columns, row_count=len(state.current_df) if state.current_df is not None else 0,
    )
    state.meta_mgr.register(meta)
    print(f"  ✓ 已注册: {db}.{schema}.{table}")


def _search_catalog():
    """搜索目录"""
    keyword = get_input("搜索关键词", "")
    results = state.meta_mgr.search(keyword=keyword)
    if not results:
        print("  (无结果)")
        return
    for m in results:
        print(f"  [{m.layer}] {m.database}.{m.schema}.{m.table_name}")
        print(f"    描述: {m.description}, 负责人: {m.owner}, 行数: {m.row_count}")


def _add_lineage():
    """添加血缘"""
    source = get_input("来源表 (如 ods.raw_data)")
    target = get_input("目标表 (如 dwd.clean_data)")
    transform = get_input("转换类型 (etl/aggregate/join/filter)", "etl")
    state.lineage.add_edge(source, target, transform)
    print(f"  ✓ 血缘: {source} → {target} ({transform})")


def _trace_lineage():
    """追溯血缘"""
    table = get_input("表名")
    direction = get_input("方向 (up=上游/down=下游/both=双向)", "both")
    if direction in ("up", "both"):
        upstream = state.lineage.trace_upstream(table)
        print(f"\n  上游 ({len(upstream)} 项):")
        for u in upstream:
            print(f"    {'  ' * u['depth']}← {u['table']} ({u['transform_type']})")
    if direction in ("down", "both"):
        downstream = state.lineage.trace_downstream(table)
        print(f"\n  下游 ({len(downstream)} 项):")
        for d in downstream:
            print(f"    {'  ' * d['depth']}→ {d['table']} ({d['transform_type']})")


def _manage_permissions():
    """权限管理"""
    print("""
    [a] 创建用户
    [b] 检查权限
    [c] 查看用户信息
""")
    sub = input("    选择: ").strip()
    if sub == "a":
        username = get_input("用户名")
        roles = get_input("角色 (逗号分隔: admin/developer/analyst/viewer)", "viewer")
        dept = get_input("部门", "")
        state.ac.create_user(username, roles=[r.strip() for r in roles.split(",")],
                             department=dept)
        print(f"  ✓ 已创建用户: {username}")
    elif sub == "b":
        username = get_input("用户名")
        perm = get_input("权限 (read/write/delete/export)")
        table = get_input("表名 (可选)", "")
        result = state.ac.check_permission(username, perm, table)
        print(f"  {'✓ 允许' if result else '✗ 拒绝'}: {username} → {perm} on {table or '全部'}")
    elif sub == "c":
        username = get_input("用户名")
        try:
            info = state.ac.get_user_permissions(username)
            print(f"  用户: {info['username']}, 活跃: {info['is_active']}")
            for r in info["roles"]:
                print(f"    角色: {r['name']}, 权限: {r['permissions']}")
        except Exception as e:
            print(f"  ✗ {e}")


def _mask_data():
    """数据脱敏"""
    if state.current_df is None:
        print("  ✗ 请先加载数据")
        return
    print(f"  可用列: {list(state.current_df.columns)}")
    col = get_input("脱敏列")
    strategy = get_input("策略 (mask_phone/mask_email/mask_name/mask_id_card/mask_all/hash_value)", "mask_all")
    state.masker.add_rule(col, strategy)
    result = state.masker.mask(state.current_df)
    print(f"  ✓ 脱敏完成")
    print_table(result[[col]].head(10))


def _view_audit():
    """审计日志"""
    entries = state.audit.query(limit=20)
    if not entries:
        print("  (暂无审计日志)")
        return
    for e in entries:
        print(f"  [{e.timestamp}] {e.user} {e.action} → {e.resource}")


# ===========================================================================
# 模块 4: 数据服务化
# ===========================================================================
def menu_service():
    """数据服务化"""
    print_header("数据服务化")
    print("""
  [1] 生成 JWT Token
  [2] 验证 Token
  [3] 注册数据服务 API
  [4] 搜索数据服务
  [5] 订阅数据服务
  [0] 返回主菜单
""")
    choice = input("  请选择: ").strip()

    if choice == "1":
        username = get_input("用户名")
        roles = get_input("角色 (逗号分隔)", "viewer")
        token = state.token_mgr.create_token(username, roles=[r.strip() for r in roles.split(",")])
        print(f"  ✓ Token:\n  {token}")
    elif choice == "2":
        token = get_input("Token")
        try:
            payload = state.token_mgr.verify_token(token)
            print(f"  ✓ 有效: user={payload['sub']}, roles={payload['roles']}")
        except Exception as e:
            print(f"  ✗ {e}")
    elif choice == "3":
        api_id = get_input("API ID")
        name = get_input("服务名称")
        endpoint = get_input("端点 (如 /api/v1/users)", "/api/v1/")
        owner = get_input("负责人", "")
        state.svc_catalog.register_api(api_id, name, endpoint, owner=owner)
        print(f"  ✓ 已注册: [{api_id}] {name} → {endpoint}")
    elif choice == "4":
        keyword = get_input("搜索关键词", "")
        results = state.svc_catalog.search(keyword=keyword)
        if not results:
            print("  (无结果)")
            return
        for api in results:
            print(f"  [{api.api_id}] {api.name} → {api.endpoint} ({api.status})")
    elif choice == "5":
        subscriber = get_input("订阅者")
        api_id = get_input("API ID")
        try:
            state.svc_catalog.subscribe(subscriber, api_id)
            print(f"  ✓ 订阅成功: {subscriber} → {api_id}")
        except Exception as e:
            print(f"  ✗ {e}")


# ===========================================================================
# 模块 5: 组织与团队
# ===========================================================================
def menu_organization():
    """组织与团队"""
    print_header("组织与团队")
    print("""
  [1] 创建团队
  [2] 添加成员
  [3] 查看团队信息
  [4] 创建工作流任务
  [5] 审批任务
  [6] 执行任务
  [0] 返回主菜单
""")
    choice = input("  请选择: ").strip()

    if choice == "1":
        team_id = get_input("团队ID")
        name = get_input("团队名称")
        owner = get_input("负责人")
        state.team_mgr.register_member(owner, owner)
        state.team_mgr.create_team(team_id, name, owner)
        print(f"  ✓ 团队已创建: {team_id}")
    elif choice == "2":
        team_id = get_input("团队ID")
        username = get_input("成员用户名")
        roles = get_input("角色 (逗号分隔)", "viewer")
        state.team_mgr.register_member(username, username, roles=[r.strip() for r in roles.split(",")])
        state.team_mgr.add_member(team_id, username)
        print(f"  ✓ {username} 已加入 {team_id}")
    elif choice == "3":
        team_id = get_input("团队ID")
        team = state.team_mgr.get_team(team_id)
        if team:
            print(f"  团队: {team.name}")
            print(f"  负责人: {team.owner}")
            print(f"  成员: {team.members}")
            print(f"  数据域: {team.data_domains}")
        else:
            print("  ✗ 团队不存在")
    elif choice == "4":
        name = get_input("任务名称")
        task_type = get_input("任务类型 (data_sync/data_publish/access_request)", "data_publish")
        creator = get_input("创建者")
        assignee = get_input("审批人")
        task = state.workflow.create_task(name, task_type, creator=creator, assignee=assignee)
        print(f"  ✓ 任务已创建: {task.task_id}")
    elif choice == "5":
        task_id = get_input("任务ID")
        approver = get_input("审批人")
        comment = get_input("审批意见", "")
        try:
            state.workflow.approve(task_id, approved_by=approver, comment=comment)
            print(f"  ✓ 审批通过: {task_id}")
        except Exception as e:
            print(f"  ✗ {e}")
    elif choice == "6":
        task_id = get_input("任务ID")
        try:
            result = state.workflow.execute(task_id)
            print(f"  ✓ 执行结果: {result}")
        except Exception as e:
            print(f"  ✗ {e}")


# ===========================================================================
# 模块 6: 性能优化
# ===========================================================================
def menu_performance():
    """性能优化"""
    print_header("性能优化")
    print("""
  [1] 缓存测试 (set/get)
  [2] 查看缓存统计
  [3] 性能报告
  [4] 慢操作记录
  [0] 返回主菜单
""")
    choice = input("  请选择: ").strip()

    if choice == "1":
        key = get_input("缓存 Key")
        action = get_input("操作 (set/get/del)", "set")
        if action == "set":
            val = get_input("值", "hello")
            state.cache.set(key, val)
            print(f"  ✓ 已缓存: {key}")
        elif action == "get":
            val = state.cache.get(key)
            print(f"  {'✓ 命中' if val is not None else '✗ 未命中'}: {val}")
        elif action == "del":
            state.cache.delete(key)
            print(f"  ✓ 已删除: {key}")
    elif choice == "2":
        stats = state.cache.stats
        print(f"  缓存大小: {stats['size']} / {stats['max_size']}")
        print(f"  命中: {stats['hits']}, 未命中: {stats['misses']}")
        print(f"  命中率: {stats['hit_rate']:.2%}")
    elif choice == "3":
        report = state.monitor.report()
        print(f"  慢操作数: {report['slow_query_count']}")
        for k, v in report["metrics"]["histograms"].items():
            print(f"  [{k}] count={v['count']}, avg={v['avg']:.4f}s, p95={v['p95']:.4f}s")
    elif choice == "4":
        report = state.monitor.report()
        if report["slow_queries"]:
            for sq in report["slow_queries"]:
                print(f"  [{sq['timestamp']}] {sq['query_name']}: {sq['duration_sec']}s")
        else:
            print("  (无慢操作记录)")


# ===========================================================================
# 系统功能
# ===========================================================================
def menu_system():
    """系统管理"""
    print_header("系统管理")
    print("""
  [1] 查看系统状态
  [2] 初始化演示数据
  [3] 清空工作区
  [0] 返回主菜单
""")
    choice = input("  请选择: ").strip()

    if choice == "1":
        print(f"  项目: {state.config.project_name}")
        print(f"  版本: v1.0.0")
        print(f"  当前数据: {'有' if state.current_df is not None else '无'}")
        if state.current_df is not None:
            print(f"  数据形状: {state.current_df.shape}")
        tables = state.dw.list_tables()
        print(f"  仓库表数: {len(tables)}")
    elif choice == "2":
        _setup_demo()
    elif choice == "3":
        confirm = input("  确认清空? (yes/no): ").strip().lower()
        if confirm == "yes":
            import shutil
            for d in ["workspace"]:
                if os.path.exists(d):
                    shutil.rmtree(d)
            state._initialized = False
            state.init()
            print("  ✓ 工作区已清空并重新初始化")


def _setup_demo():
    """初始化演示数据"""
    print("\n  正在初始化演示数据...")
    # 生成数据
    _generate_sample_data()
    # 写入仓库
    state.dw.ingest("ods", "users", state.current_df, description="用户原始数据")
    # 注册元数据
    meta = TableMetadata(
        database="demo", schema="public", table_name="users",
        description="用户基础信息表", owner="admin", layer="ods",
        columns=[ColumnMeta(name=c) for c in state.current_df.columns],
        row_count=len(state.current_df),
    )
    state.meta_mgr.register(meta)
    # 创建用户
    state.ac.create_user("admin", roles=["admin"], department="数据部")
    state.ac.create_user("analyst", roles=["analyst"], department="业务部")
    # 血缘
    state.lineage.add_edge("ods.users", "dwd.users", "etl", pipeline_name="用户清洗")
    # 审计
    state.audit.log("admin", "init", "system", detail="初始化演示数据")
    state.audit.flush()
    print("  ✓ 演示数据初始化完成")
    print("    - 100 行用户数据已写入 ODS 层")
    print("    - 元数据已注册")
    print("    - 2 个用户已创建 (admin/analyst)")
    print("    - 血缘关系已添加")


# ===========================================================================
# 主菜单
# ===========================================================================
def main_menu():
    """主菜单"""
    print("""
╔══════════════════════════════════════════════════════╗
║              数据中台 (Data Middle Platform)         ║
╠══════════════════════════════════════════════════════╣
║                                                      ║
║  [1] 📥 数据采集与接入                               ║
║  [2] 💾 数据存储与计算                               ║
║  [3] 🔒 数据治理与安全                               ║
║  [4] 🌐 数据服务化                                   ║
║  [5] 👥 组织与团队                                   ║
║  [6] ⚡ 性能优化                                     ║
║  [7] ⚙️  系统管理                                    ║
║                                                      ║
║  [0] 退出                                            ║
║                                                      ║
╚══════════════════════════════════════════════════════╝
""")
    return input("  请选择模块: ").strip()


def run():
    """主循环"""
    state.init()

    while True:
        choice = main_menu()

        if choice == "1":
            menu_ingestion()
            pause()
        elif choice == "2":
            menu_storage()
            pause()
        elif choice == "3":
            menu_governance()
            pause()
        elif choice == "4":
            menu_service()
            pause()
        elif choice == "5":
            menu_organization()
            pause()
        elif choice == "6":
            menu_performance()
            pause()
        elif choice == "7":
            menu_system()
            pause()
        elif choice == "0":
            print("\n  感谢使用数据中台，再见!\n")
            break
        else:
            print("  ✗ 无效选择")
            pause()


if __name__ == "__main__":
    run()

