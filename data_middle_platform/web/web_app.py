"""
数据中台 - Web 应用 (B/S 架构)
===============================
基于 Flask 的 Web 后端，提供 RESTful API。

运行:
    pip install flask
    python web_app.py
    浏览器打开 http://localhost:5000
"""

import sys
import os
import json
import time
import threading
import traceback
import uuid
from datetime import datetime, timedelta

# 将项目根目录加入 sys.path (web_app.py 在 web/ 子目录，需要向上3层)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import pandas as pd
from flask import Flask, render_template, request, jsonify, send_from_directory

from data_middle_platform.common import db
from data_middle_platform.data_ingestion import (
    ConnectorRegistry, FileConnector, ETLPipeline,
)
from data_middle_platform.storage_compute import DataWarehouse, DataLake, ComputeEngine
from data_middle_platform.governance_security import (
    MetadataManager, DataLineage, AccessController, DataMasker, AuditLogger,
)
from data_middle_platform.governance_security.metadata.catalog import TableMetadata, ColumnMeta
from data_middle_platform.data_service import TokenManager, DataServiceCatalog
from data_middle_platform.organization import TeamManager, WorkflowEngine
from data_middle_platform.performance import CacheManager, PerformanceMonitor


# ===========================================================================
# MySQL 初始化
# ===========================================================================
db.configure(host="localhost", port=3306, user="root", password="wanghw3451", database="data_middle_platform")
db.init_database()


# ===========================================================================
# Flask 应用初始化
# ===========================================================================
app = Flask(__name__,
            template_folder="templates",
            static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50MB

WORKSPACE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workspace")
os.makedirs(WORKSPACE, exist_ok=True)


# ===========================================================================
# 全局状态
# ===========================================================================
class AppState:
    def __init__(self):
        self.dw = DataWarehouse()
        self.lake = DataLake(os.path.join(WORKSPACE, "lake"))
        self.engine = ComputeEngine()
        self.cache = CacheManager()
        self.monitor = PerformanceMonitor(storage_path=os.path.join(WORKSPACE, "monitor"))
        self.ac = AccessController()
        self.masker = DataMasker()
        self.audit = AuditLogger()
        self.meta_mgr = MetadataManager()
        self.lineage = DataLineage()
        self.team_mgr = TeamManager()
        self.workflow = WorkflowEngine()
        self.token_mgr = TokenManager()
        self.svc_catalog = DataServiceCatalog()
        self.current_df: pd.DataFrame = None
        self.df_name: str = ""
        # 数据源 (MySQL)
        self.datasources: dict = {}
        self._load_datasources()
        # 报表平台 (MySQL)
        self.reports: dict = {}
        self._load_reports()
        # 调度任务 (MySQL)
        self.schedules: dict = {}
        self._schedule_timers: dict = {}
        self._load_schedules()
        # 抽取映射 (MySQL)
        self.extract_mappings: list = []
        self._load_extract_mappings()

    # --- 数据源 ---
    def _load_datasources(self):
        try:
            rows = db.query_all("SELECT name, type, description, config_json, status, last_test, created_at FROM datasources")
            for row in rows:
                cfg = json.loads(row['config_json']) if row.get('config_json') else {}
                self.datasources[row['name']] = {
                    "type": row['type'], "description": row.get('description', ''),
                    "status": row.get('status', 'unknown'),
                    "last_test": str(row['last_test']) if row.get('last_test') else None,
                    "created_at": str(row.get('created_at', '')),
                    **cfg,
                }
        except Exception:
            self.datasources = {}

    def _save_datasources(self):
        """全量同步数据源到 MySQL"""
        for name, ds in self.datasources.items():
            cfg = {k: v for k, v in ds.items() if k not in ("type", "description", "status", "last_test", "created_at")}
            db.execute(
                """INSERT INTO datasources (name, type, description, config_json, status, last_test)
                   VALUES (%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE
                   type=VALUES(type), description=VALUES(description), config_json=VALUES(config_json),
                   status=VALUES(status), last_test=VALUES(last_test)""",
                (name, ds.get("type", ""), ds.get("description", ""),
                 json.dumps(cfg, ensure_ascii=False),
                 ds.get("status", "unknown"),
                 ds.get("last_test")),
            )

    # --- 报表 ---
    def _load_reports(self):
        try:
            rows = db.query_all("SELECT * FROM reports")
            for row in rows:
                cfg = json.loads(row['config_json']) if row.get('config_json') else {}
                data = json.loads(row['data_json']) if row.get('data_json') else None
                self.reports[row['report_id']] = {
                    "report_id": row['report_id'], "name": row.get('name', ''),
                    "type": row.get('type', 'table'), "description": row.get('description', ''),
                    "created_by": row.get('created_by', ''), "status": row.get('status', 'draft'),
                    "created_at": str(row.get('created_at', '')),
                    "generated_at": str(row['generated_at']) if row.get('generated_at') else None,
                    "config": cfg, "data": data,
                }
        except Exception:
            self.reports = {}

    def _save_reports(self):
        for rid, r in self.reports.items():
            db.execute(
                """INSERT INTO reports (report_id, name, type, description, created_by, status, config_json, data_json, generated_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE
                   name=VALUES(name), type=VALUES(type), description=VALUES(description),
                   status=VALUES(status), config_json=VALUES(config_json), data_json=VALUES(data_json),
                   generated_at=VALUES(generated_at)""",
                (rid, r.get("name", ""), r.get("type", "table"), r.get("description", ""),
                 r.get("created_by", ""), r.get("status", "draft"),
                 json.dumps(r.get("config", {}), ensure_ascii=False),
                 json.dumps(r.get("data"), ensure_ascii=False) if r.get("data") else None,
                 r.get("generated_at")),
            )

    # --- 调度任务 ---
    def _load_schedules(self):
        try:
            rows = db.query_all("SELECT * FROM schedules")
            for row in rows:
                cfg = json.loads(row['config_json']) if row.get('config_json') else {}
                logs = json.loads(row['logs_json']) if row.get('logs_json') else []
                self.schedules[row['schedule_id']] = {
                    "schedule_id": row['schedule_id'], "name": row.get('name', ''),
                    "task_type": row.get('task_type', 'etl'), "interval_sec": row.get('interval_sec', 60),
                    "description": row.get('description', ''), "created_by": row.get('created_by', ''),
                    "created_at": str(row.get('created_at', '')),
                    "status": row.get('status', 'stopped'),
                    "last_run": str(row['last_run']) if row.get('last_run') else None,
                    "next_run": str(row['next_run']) if row.get('next_run') else None,
                    "run_count": row.get('run_count', 0),
                    "last_status": row.get('last_status'), "last_error": row.get('last_error'),
                    "config": cfg, "logs": logs,
                }
        except Exception:
            self.schedules = {}

    def _save_schedules(self):
        for sid, s in self.schedules.items():
            db.execute(
                """INSERT INTO schedules (schedule_id, name, task_type, interval_sec, description, created_by,
                   status, config_json, last_run, next_run, run_count, last_status, last_error, logs_json)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE
                   name=VALUES(name), task_type=VALUES(task_type), interval_sec=VALUES(interval_sec),
                   status=VALUES(status), config_json=VALUES(config_json), last_run=VALUES(last_run),
                   next_run=VALUES(next_run), run_count=VALUES(run_count), last_status=VALUES(last_status),
                   last_error=VALUES(last_error), logs_json=VALUES(logs_json)""",
                (sid, s.get("name", ""), s.get("task_type", "etl"), s.get("interval_sec", 60),
                 s.get("description", ""), s.get("created_by", ""),
                 s.get("status", "stopped"),
                 json.dumps(s.get("config", {}), ensure_ascii=False),
                 s.get("last_run"), s.get("next_run"),
                 s.get("run_count", 0), s.get("last_status"), s.get("last_error"),
                 json.dumps(s.get("logs", []), ensure_ascii=False)),
            )

    # --- 抽取映射 ---
    def _load_extract_mappings(self):
        try:
            rows = db.query_all(
                "SELECT id, name, datasource, src_table, extract_sql, target_layer, target_table, "
                "description, last_status, last_run, last_rows, last_error FROM extract_mappings ORDER BY id"
            )
            self.extract_mappings = [dict(r) for r in rows]
        except Exception:
            self.extract_mappings = []

    def _save_extract_mapping(self, m: dict, mapping_id: int = None):
        """插入或更新单条抽取映射"""
        if mapping_id is not None:
            db.execute(
                """UPDATE extract_mappings SET name=%s, datasource=%s, src_table=%s, extract_sql=%s,
                   target_layer=%s, target_table=%s, description=%s WHERE id=%s""",
                (m["name"], m["datasource"], m.get("src_table", ""), m.get("extract_sql", ""),
                 m.get("target_layer", "ods"), m["target_table"], m.get("description", ""), mapping_id),
            )
        else:
            db.execute(
                """INSERT INTO extract_mappings (name, datasource, src_table, extract_sql, target_layer, target_table, description)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (m["name"], m["datasource"], m.get("src_table", ""), m.get("extract_sql", ""),
                 m.get("target_layer", "ods"), m["target_table"], m.get("description", "")),
            )

    def _update_extract_status(self, idx: int, status: str, rows: int = 0, error: str = ""):
        """更新抽取映射执行状态"""
        if 0 <= idx < len(self.extract_mappings):
            m = self.extract_mappings[idx]
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            db.execute(
                "UPDATE extract_mappings SET last_status=%s, last_run=%s, last_rows=%s, last_error=%s WHERE id=%s",
                (status, now, rows, error, m["id"]),
            )
            m["last_status"] = status
            m["last_run"] = now
            m["last_rows"] = rows
            m["last_error"] = error


state = AppState()


def ok(data=None, message="success"):
    return jsonify({"code": 200, "message": message, "data": data})


def err(message, code=400):
    return jsonify({"code": code, "message": message, "data": None}), code


def df_to_response(df: pd.DataFrame, name: str = ""):
    """DataFrame 转 JSON 响应"""
    return {
        "columns": list(df.columns),
        "data": df.fillna("").to_dict(orient="records"),
        "shape": list(df.shape),
        "name": name or state.df_name,
    }


def build_sqlalchemy_url(ds: dict) -> str:
    """根据数据源配置构建 SQLAlchemy 连接 URL"""
    driver = ds.get("driver", "sqlite")
    if driver == "sqlite":
        return f"sqlite:///{ds.get('database', 'test.db')}"
    elif driver == "mysql":
        return f"mysql+pymysql://{ds.get('user', '')}:{ds.get('password', '')}@{ds.get('host', 'localhost')}:{ds.get('port', '3306')}/{ds.get('database', '')}?charset=utf8mb4"
    elif driver == "postgresql":
        return f"postgresql+psycopg2://{ds.get('user', '')}:{ds.get('password', '')}@{ds.get('host', 'localhost')}:{ds.get('port', '5432')}/{ds.get('database', '')}"
    else:
        return f"{driver}://{ds.get('user', '')}:{ds.get('password', '')}@{ds.get('host', 'localhost')}:{ds.get('port', '3306')}/{ds.get('database', '')}"


# ===========================================================================
# 页面路由
# ===========================================================================
@app.route("/")
def index():
    return render_template("index.html")


# ===========================================================================
# API: 系统状态
# ===========================================================================
@app.route("/api/status")
def api_status():
    tables = state.dw.list_tables()
    return ok({
        "project": state.config.project_name,
        "version": "1.0.0",
        "has_data": state.current_df is not None,
        "data_shape": list(state.current_df.shape) if state.current_df is not None else [],
        "data_name": state.df_name,
        "warehouse_tables": len(tables),
        "cache_stats": state.cache.stats,
        "perf_report": state.monitor.report(),
    })




# ===========================================================================
# API: 抽取映射
# ===========================================================================
@app.route("/api/extract/list")
def api_extract_list():
    """获取抽取映射列表"""
    return ok(state.extract_mappings)


@app.route("/api/extract/add", methods=["POST"])
def api_extract_add():
    """新增抽取映射"""
    data = request.json or {}
    m = {
        "name": data.get("name", "").strip(),
        "datasource": data.get("datasource", ""),
        "src_table": data.get("src_table", ""),
        "extract_sql": data.get("sql", ""),
        "target_layer": data.get("layer", "ods"),
        "target_table": data.get("target_table", ""),
        "description": data.get("description", ""),
    }
    if not m["name"]:
        return err("请填写映射名称")
    if not m["datasource"]:
        return err("请选择数据源")
    if not m["target_table"]:
        return err("请填写目的表名")
    state._save_extract_mapping(m)
    state._load_extract_mappings()  # 重新加载以获取最新 id
    state.audit.log("web_user", "add_extract_mapping", m["name"])
    return ok(message=f"抽取映射 [{m['name']}] 已添加")


@app.route("/api/extract/update", methods=["POST"])
def api_extract_update():
    """编辑抽取映射"""
    data = request.json or {}
    idx = data.get("index")
    if idx is None or idx < 0 or idx >= len(state.extract_mappings):
        return err("映射索引无效")
    m = state.extract_mappings[idx]
    m["name"] = data.get("name", m["name"]).strip()
    m["datasource"] = data.get("datasource", m["datasource"])
    m["src_table"] = data.get("src_table", m.get("src_table", ""))
    m["extract_sql"] = data.get("sql", m.get("extract_sql", ""))
    m["target_layer"] = data.get("layer", m.get("target_layer", "ods"))
    m["target_table"] = data.get("target_table", m["target_table"]).strip()
    m["description"] = data.get("description", m.get("description", ""))
    state._save_extract_mapping(m, mapping_id=m["id"])
    state.audit.log("web_user", "edit_extract_mapping", m["name"])
    return ok(message=f"抽取映射 [{m['name']}] 已更新")


@app.route("/api/extract/delete", methods=["POST"])
def api_extract_delete():
    """删除抽取映射"""
    data = request.json or {}
    idx = data.get("index")
    if idx is None or idx < 0 or idx >= len(state.extract_mappings):
        return err("映射索引无效")
    m = state.extract_mappings[idx]
    db.execute("DELETE FROM extract_mappings WHERE id=%s", (m["id"],))
    state.extract_mappings.pop(idx)
    state.audit.log("web_user", "delete_extract_mapping", m.get("name", ""))
    return ok(message="抽取映射已删除")


@app.route("/api/extract/execute", methods=["POST"])
def api_extract_execute():
    """执行抽取映射: 从数据源查询数据并写入仓库"""
    data = request.json or {}
    idx = data.get("index")
    if idx is None or idx < 0 or idx >= len(state.extract_mappings):
        return err("映射索引无效")
    m = state.extract_mappings[idx]
    ds_name = m["datasource"]
    ds = state.datasources.get(ds_name)
    if not ds:
        state._update_extract_status(idx, "failed", error=f"数据源 [{ds_name}] 不存在")
        return err(f"数据源 [{ds_name}] 不存在")

    try:
        from sqlalchemy import create_engine, text as sql_text
        url = build_sqlalchemy_url(ds)
        engine = create_engine(url, pool_pre_ping=True)

        # 构建抽取 SQL
        sql = m.get("extract_sql", "").strip()
        if not sql:
            src_table = m.get("src_table", "").strip()
            if not src_table:
                raise Exception("未配置源表或抽取SQL")
            sql = f"SELECT * FROM {src_table}"

        # 执行抽取
        df = pd.read_sql(sql_text(sql), engine)
        engine.dispose()

        # 写入仓库
        layer = m.get("target_layer", "ods")
        target_table = m["target_table"]
        desc = m.get("description", f"抽取自 {ds_name}")
        state.dw.ingest(layer, target_table, df, description=desc)

        # 注册元数据
        meta = TableMetadata(
            database=ds_name, schema="", table_name=target_table,
            description=desc, owner="web_user", layer=layer,
            columns=[ColumnMeta(name=c) for c in df.columns],
            row_count=len(df),
        )
        state.meta_mgr.register(meta)

        # 记录血缘
        state.lineage.add_edge(
            f"{ds_name}.{m.get('src_table', '')}",
            f"{layer}.{target_table}",
            "extract",
            pipeline_name=m["name"],
        )

        state._update_extract_status(idx, "success", rows=len(df))
        state.audit.log("web_user", "execute_extract", m["name"],
                        detail=f"抽取 {len(df)} 行 → {layer}.{target_table}")
        return ok(message=f"抽取成功: {len(df)} 行写入 {layer}.{target_table}")

    except Exception as e:
        state._update_extract_status(idx, "failed", error=str(e))
        return err(f"抽取失败: {e}")


# ===========================================================================
# API: 模块1 - 数据采集
# ===========================================================================
@app.route("/api/ingest/upload", methods=["POST"])
def api_upload():
    """上传文件导入数据"""
    if "file" not in request.files:
        return err("未选择文件")
    f = request.files["file"]
    if not f.filename:
        return err("文件名为空")

    fname = f.filename.lower()
    try:
        if fname.endswith(".csv"):
            df = pd.read_csv(f, encoding="utf-8")
        elif fname.endswith((".xlsx", ".xls")):
            df = pd.read_excel(f)
        elif fname.endswith(".json"):
            df = pd.read_json(f)
        elif fname.endswith(".parquet"):
            import tempfile
            with tempfile.NamedTemporaryFile(delete=False, suffix=".parquet") as tmp:
                f.save(tmp.name)
                df = pd.read_parquet(tmp.name)
                os.unlink(tmp.name)
        else:
            return err("不支持的文件格式 (仅支持 csv/xlsx/json/parquet)")

        state.current_df = df
        state.df_name = f.filename
        state.audit.log("web_user", "upload", f.filename, detail=f"上传 {len(df)} 行")
        return ok(df_to_response(df, f.filename), f"导入成功: {len(df)} 行 × {len(df.columns)} 列")
    except Exception as e:
        return err(f"导入失败: {e}")


@app.route("/api/ingest/generate", methods=["POST"])
def api_generate():
    """生成示例数据"""
    data = request.json or {}
    rows = int(data.get("rows", 100))
    df = pd.DataFrame({
        "id": range(1, rows + 1),
        "name": [f"用户_{i}" for i in range(1, rows + 1)],
        "email": [f"user{i}@example.com" for i in range(1, rows + 1)],
        "phone": [f"138{i:08d}" for i in range(1, rows + 1)],
        "department": ["技术部", "市场部", "财务部", "人事部"] * (rows // 4 + 1),
        "salary": [8000 + (i % 50) * 200 for i in range(1, rows + 1)],
        "age": [22 + (i % 30) for i in range(1, rows + 1)],
    })
    state.current_df = df
    state.df_name = f"生成的示例数据 ({rows}行)"
    return ok(df_to_response(df, state.df_name))


@app.route("/api/ingest/etl", methods=["POST"])
def api_etl():
    """运行 ETL"""
    if state.current_df is None:
        return err("请先加载数据")
    data = request.json or {}
    pipeline = ETLPipeline("Web ETL")
    steps = []
    if data.get("dedup"):
        pipeline.add_transform("去重", ETLPipeline.deduplicate())
        steps.append("去重")
    null_cols = data.get("null_cols")
    if null_cols:
        cols = [c.strip() for c in null_cols.split(",")]
        pipeline.add_transform("去空值", ETLPipeline.filter_nulls(subset=cols))
        steps.append("去空值")
    min_age = data.get("min_age")
    if min_age and "age" in state.current_df.columns:
        v = int(min_age)
        pipeline.add_transform("年龄过滤", ETLPipeline.filter_rows(lambda d: d["age"] >= v))
        steps.append("年龄过滤")
    if not steps:
        return err("未选择任何清洗步骤")
    result_df, report = pipeline.run(state.current_df)
    state.current_df = result_df
    state.df_name = f"清洗后数据 (原{len(state.current_df)}行)"
    return ok({
        "df": df_to_response(result_df),
        "steps": [{"name": sr.step_name, "rows_in": sr.rows_in, "rows_out": sr.rows_out, "status": sr.status}
                  for sr in report.step_results],
        "total_duration": round(report.total_duration_sec, 4),
    })


@app.route("/api/ingest/data")
def api_get_data():
    """获取当前数据"""
    if state.current_df is None:
        return ok({"has_data": False})
    return ok(df_to_response(state.current_df))


@app.route("/api/ingest/export", methods=["POST"])
def api_export():
    """导出数据"""
    if state.current_df is None:
        return err("暂无数据")
    data = request.json or {}
    fmt = data.get("format", "csv")
    if fmt == "csv":
        csv_str = state.current_df.to_csv(index=False, encoding="utf-8")
        from flask import Response
        return Response(
            csv_str,
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment;filename=export.csv"}
        )
    elif fmt == "json":
        json_str = state.current_df.to_json(orient="records", force_ascii=False, indent=2)
        from flask import Response
        return Response(
            json_str,
            mimetype="application/json",
            headers={"Content-Disposition": "attachment;filename=export.json"}
        )
    return err("不支持的导出格式")


# ===========================================================================
# API: 数据源管理
# ===========================================================================
@app.route("/api/datasource/list")
def api_ds_list():
    """列出所有数据源"""
    sources = []
    for name, ds in state.datasources.items():
        sources.append({"name": name, **ds})
    return ok(sources)


@app.route("/api/datasource/add", methods=["POST"])
def api_ds_add():
    """添加数据源"""
    data = request.json or {}
    name = data.get("name", "").strip()
    ds_type = data.get("type", "")
    if not name:
        return err("请填写数据源名称")
    if not ds_type:
        return err("请选择数据源类型")

    config = {
        "type": ds_type,
        "description": data.get("description", ""),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": "unknown",
    }

    if ds_type == "database":
        config.update({
            "driver": data.get("driver", "sqlite"),
            "host": data.get("host", "localhost"),
            "port": data.get("port", "3306"),
            "user": data.get("user", ""),
            "password": data.get("password", ""),
            "database": data.get("database", ""),
        })
    elif ds_type == "api":
        config.update({
            "base_url": data.get("base_url", ""),
            "api_key": data.get("api_key", ""),
            "method": data.get("method", "GET"),
            "endpoint": data.get("endpoint", ""),
            "data_key": data.get("data_key", ""),
            "headers": data.get("headers", ""),
        })
    elif ds_type == "file_url":
        config.update({
            "url": data.get("url", ""),
            "file_type": data.get("file_type", "csv"),
        })
    elif ds_type == "kafka":
        config.update({
            "bootstrap_servers": data.get("bootstrap_servers", "localhost:9092"),
            "topic": data.get("topic", ""),
            "group_id": data.get("group_id", "data_platform_group"),
        })
    elif ds_type == "local_file":
        config.update({
            "file_path": data.get("file_path", ""),
            "file_type": data.get("file_type", "csv"),
        })
    else:
        return err(f"不支持的数据源类型: {ds_type}")

    state.datasources[name] = config
    state._save_datasources()
    state.audit.log("web_user", "add_datasource", name, detail=f"类型={ds_type}")
    return ok(message=f"数据源 [{name}] 已添加")


@app.route("/api/datasource/update", methods=["POST"])
def api_ds_update():
    """编辑数据源"""
    data = request.json or {}
    old_name = data.get("old_name", "").strip()
    new_name = data.get("name", "").strip()
    if not old_name:
        return err("缺少原数据源名称")
    if old_name not in state.datasources:
        return err(f"数据源 [{old_name}] 不存在")
    if not new_name:
        return err("请填写数据源名称")

    ds = state.datasources[old_name]
    ds_type = ds.get("type", "")

    # 更新通用字段
    ds["description"] = data.get("description", ds.get("description", ""))

    # 更新类型相关字段
    if ds_type == "database":
        ds.update({
            "driver": data.get("driver", ds.get("driver", "sqlite")),
            "host": data.get("host", ds.get("host", "localhost")),
            "port": data.get("port", ds.get("port", "3306")),
            "user": data.get("user", ds.get("user", "")),
            "password": data.get("password", ds.get("password", "")),
            "database": data.get("database", ds.get("database", "")),
        })
    elif ds_type == "api":
        ds.update({
            "base_url": data.get("base_url", ds.get("base_url", "")),
            "endpoint": data.get("endpoint", ds.get("endpoint", "")),
            "api_key": data.get("api_key", ds.get("api_key", "")),
            "data_key": data.get("data_key", ds.get("data_key", "")),
            "method": data.get("method", ds.get("method", "GET")),
            "headers": data.get("headers", ds.get("headers", "")),
        })
    elif ds_type == "file_url":
        ds.update({
            "url": data.get("url", ds.get("url", "")),
            "file_type": data.get("file_type", ds.get("file_type", "csv")),
        })
    elif ds_type == "kafka":
        ds.update({
            "bootstrap_servers": data.get("bootstrap_servers", ds.get("bootstrap_servers", "localhost:9092")),
            "topic": data.get("topic", ds.get("topic", "")),
            "group_id": data.get("group_id", ds.get("group_id", "data_platform_group")),
        })
    elif ds_type == "local_file":
        ds.update({
            "file_path": data.get("file_path", ds.get("file_path", "")),
            "file_type": data.get("file_type", ds.get("file_type", "csv")),
        })

    # 如果名称变更，需要迁移 key
    if new_name != old_name:
        if new_name in state.datasources:
            return err(f"数据源名称 [{new_name}] 已存在")
        state.datasources[new_name] = state.datasources.pop(old_name)

    state._save_datasources()
    state.audit.log("web_user", "edit_datasource", new_name, detail=f"原名称={old_name}")
    return ok(message=f"数据源 [{new_name}] 已更新")


@app.route("/api/datasource/delete", methods=["POST"])
def api_ds_delete():
    """删除数据源"""
    data = request.json or {}
    name = data.get("name", "")
    if name in state.datasources:
        del state.datasources[name]
        # 同步删除 MySQL 记录
        db.execute("DELETE FROM datasources WHERE name=%s", (name,))
        state.audit.log("web_user", "delete_datasource", name)
        return ok(message=f"数据源 [{name}] 已删除")
    return err("数据源不存在")


@app.route("/api/datasource/test", methods=["POST"])
def api_ds_test():
    """测试数据源连接"""
    data = request.json or {}
    name = data.get("name", "")
    ds = state.datasources.get(name)
    if not ds:
        return err("数据源不存在")

    ds_type = ds["type"]
    result = {"success": False, "message": "", "detail": ""}

    try:
        if ds_type == "database":
            from sqlalchemy import create_engine, text as sql_text
            url = build_sqlalchemy_url(ds)
            driver = ds.get("driver", "sqlite")
            engine = create_engine(url, pool_pre_ping=True)
            with engine.connect() as conn:
                if driver == "sqlite":
                    tables = conn.execute(sql_text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()
                elif driver == "postgresql":
                    tables = conn.execute(sql_text("SELECT tablename FROM pg_tables WHERE schemaname='public'")).fetchall()
                else:
                    tables = conn.execute(sql_text("SHOW TABLES")).fetchall()
            engine.dispose()
            result["success"] = True
            result["message"] = f"连接成功，发现 {len(tables)} 张表"
            result["detail"] = ", ".join([t[0] for t in tables[:20]])

        elif ds_type == "api":
            import urllib.request
            import urllib.error
            url = ds.get("base_url", "").rstrip("/") + "/" + ds.get("endpoint", "").lstrip("/")
            req = urllib.request.Request(url, method=ds.get("method", "GET"))
            api_key = ds.get("api_key", "")
            if api_key:
                req.add_header("Authorization", f"Bearer {api_key}")
            headers_str = ds.get("headers", "")
            if headers_str:
                for h in headers_str.split("\n"):
                    if ":" in h:
                        k, v = h.split(":", 1)
                        req.add_header(k.strip(), v.strip())
            resp = urllib.request.urlopen(req, timeout=10)
            body = resp.read().decode("utf-8")[:500]
            result["success"] = True
            result["message"] = f"HTTP {resp.status}, 响应长度 {len(body)} 字符"
            result["detail"] = body[:300]

        elif ds_type == "file_url":
            import urllib.request
            url = ds.get("url", "")
            resp = urllib.request.urlopen(url, timeout=10)
            size = resp.headers.get("Content-Length", "unknown")
            result["success"] = True
            result["message"] = f"URL 可访问, 大小: {size} bytes"

        elif ds_type == "kafka":
            from kafka import KafkaConsumer
            consumer = KafkaConsumer(
                bootstrap_servers=ds.get("bootstrap_servers", "localhost:9092"),
                request_timeout_ms=5000,
                api_version_auto_timeout_ms=5000,
            )
            topics = consumer.topics()
            consumer.close()
            result["success"] = True
            result["message"] = f"Kafka 连接成功，发现 {len(topics)} 个 Topic"
            result["detail"] = ", ".join(list(topics)[:20])

        elif ds_type == "local_file":
            path = ds.get("file_path", "")
            if os.path.exists(path):
                size = os.path.getsize(path)
                result["success"] = True
                result["message"] = f"文件存在, 大小: {size} bytes"
            else:
                result["message"] = f"文件不存在: {path}"

        # 更新状态
        ds["status"] = "connected" if result["success"] else "failed"
        ds["last_test"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        state._save_datasources()

    except Exception as e:
        result["message"] = f"连接失败: {e}"
        ds["status"] = "failed"
        ds["last_test"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        state._save_datasources()

    return ok(result)


@app.route("/api/datasource/pull", methods=["POST"])
def api_ds_pull():
    """从数据源拉取数据"""
    data = request.json or {}
    name = data.get("name", "")
    ds = state.datasources.get(name)
    if not ds:
        return err("数据源不存在")

    ds_type = ds["type"]
    try:
        if ds_type == "database":
            from sqlalchemy import create_engine, text as sql_text
            url = build_sqlalchemy_url(ds)
            engine = create_engine(url, pool_pre_ping=True)
            query = data.get("query", "")
            table = data.get("table", "")
            if query:
                df = pd.read_sql(query, engine)
            elif table:
                df = pd.read_sql(sql_text(f"SELECT * FROM {table}"), engine)
            else:
                engine.dispose()
                return err("请填写 SQL 查询或表名")
            engine.dispose()
            state.current_df = df
            state.df_name = f"来自 {name}"
            return ok(df_to_response(df), f"拉取成功: {len(df)} 行")

        elif ds_type == "api":
            import urllib.request
            url = ds.get("base_url", "").rstrip("/") + "/" + ds.get("endpoint", "").lstrip("/")
            req = urllib.request.Request(url, method=ds.get("method", "GET"))
            api_key = ds.get("api_key", "")
            if api_key:
                req.add_header("Authorization", f"Bearer {api_key}")
            resp = urllib.request.urlopen(req, timeout=30)
            body = json.loads(resp.read().decode("utf-8"))
            data_key = ds.get("data_key", "")
            records = body.get(data_key, body) if data_key else body
            if not isinstance(records, list):
                records = [records]
            df = pd.DataFrame(records)
            state.current_df = df
            state.df_name = f"来自 {name}"
            return ok(df_to_response(df), f"拉取成功: {len(df)} 行")

        elif ds_type == "file_url":
            import urllib.request
            import tempfile
            url = ds.get("url", "")
            ft = ds.get("file_type", "csv")
            with tempfile.NamedTemporaryFile(delete=False, suffix=f".{ft}") as tmp:
                urllib.request.urlretrieve(url, tmp.name)
                if ft == "csv":
                    df = pd.read_csv(tmp.name, encoding="utf-8")
                elif ft == "json":
                    df = pd.read_json(tmp.name)
                elif ft == "parquet":
                    df = pd.read_parquet(tmp.name)
                else:
                    os.unlink(tmp.name)
                    return err(f"不支持的文件类型: {ft}")
                os.unlink(tmp.name)
            state.current_df = df
            state.df_name = f"来自 {name}"
            return ok(df_to_response(df), f"拉取成功: {len(df)} 行")

        elif ds_type == "local_file":
            path = ds.get("file_path", "")
            ft = ds.get("file_type", "csv")
            if not os.path.exists(path):
                return err(f"文件不存在: {path}")
            if ft == "csv":
                df = pd.read_csv(path, encoding="utf-8")
            elif ft in ("xlsx", "xls"):
                df = pd.read_excel(path)
            elif ft == "json":
                df = pd.read_json(path)
            elif ft == "parquet":
                df = pd.read_parquet(path)
            else:
                return err(f"不支持的文件类型: {ft}")
            state.current_df = df
            state.df_name = f"来自 {name}"
            return ok(df_to_response(df), f"拉取成功: {len(df)} 行")

        elif ds_type == "kafka":
            from kafka import KafkaConsumer
            consumer = KafkaConsumer(
                ds.get("topic", ""),
                bootstrap_servers=ds.get("bootstrap_servers", "localhost:9092"),
                group_id=ds.get("group_id", "data_platform_group"),
                auto_offset_reset="earliest",
                consumer_timeout_ms=5000,
                value_deserializer=lambda m: json.loads(m.decode("utf-8")),
            )
            records = []
            for msg in consumer:
                records.append({"topic": msg.topic, "partition": msg.partition,
                                "offset": msg.offset, "value": msg.value,
                                "timestamp": msg.timestamp})
            consumer.close()
            if not records:
                return err("Kafka 无可用消息")
            df = pd.DataFrame(records)
            state.current_df = df
            state.df_name = f"来自 {name}"
            return ok(df_to_response(df), f"拉取成功: {len(df)} 条消息")

        else:
            return err(f"不支持的数据源类型: {ds_type}")

    except Exception as e:
        return err(f"拉取数据失败: {e}")


@app.route("/api/datasource/tables", methods=["POST"])
def api_ds_tables():
    """获取数据库数据源的表列表"""
    data = request.json or {}
    name = data.get("name", "")
    ds = state.datasources.get(name)
    if not ds:
        return err("数据源不存在")
    if ds["type"] != "database":
        return err("仅数据库类型支持查询表列表")
    try:
        from sqlalchemy import create_engine, text as sql_text
        url = build_sqlalchemy_url(ds)
        driver = ds.get("driver", "sqlite")
        engine = create_engine(url, pool_pre_ping=True)
        with engine.connect() as conn:
            if driver == "sqlite":
                tables = [r[0] for r in conn.execute(sql_text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()]
            elif driver == "postgresql":
                tables = [r[0] for r in conn.execute(sql_text("SELECT tablename FROM pg_tables WHERE schemaname='public'")).fetchall()]
            else:
                tables = [r[0] for r in conn.execute(sql_text("SHOW TABLES")).fetchall()]
        engine.dispose()
        return ok(tables)
    except Exception as e:
        return err(str(e))


# ===========================================================================
# API: 模块2 - 数据存储与计算
# ===========================================================================
@app.route("/api/storage/write", methods=["POST"])
def api_storage_write():
    if state.current_df is None:
        return err("请先加载数据")
    data = request.json or {}
    layer = data.get("layer", "ods")
    table = data.get("table", "my_table")
    desc = data.get("description", "")
    try:
        rows = state.dw.ingest(layer, table, state.current_df, description=desc)
        return ok({"rows": rows}, f"写入 [{layer}.{table}]: {rows} 行")
    except Exception as e:
        return err(str(e))


@app.route("/api/storage/read", methods=["POST"])
def api_storage_read():
    data = request.json or {}
    layer = data.get("layer", "ods")
    table = data.get("table", "my_table")
    try:
        df = state.dw.read(layer, table)
        state.current_df = df
        state.df_name = f"{layer}.{table}"
        return ok(df_to_response(df))
    except Exception as e:
        return err(str(e))


@app.route("/api/storage/promote", methods=["POST"])
def api_storage_promote():
    data = request.json or {}
    layer = data.get("layer", "ods")
    table = data.get("table", "my_table")
    try:
        df = state.dw.promote(layer, table)
        state.current_df = df
        return ok(df_to_response(df), f"流转完成: {layer}.{table}")
    except Exception as e:
        return err(str(e))


@app.route("/api/storage/aggregate", methods=["POST"])
def api_aggregate():
    if state.current_df is None:
        return err("请先加载数据")
    data = request.json or {}
    group_by = data.get("group_by", "")
    agg_col = data.get("agg_col", "")
    agg_fn = data.get("agg_fn", "mean")
    if not group_by or not agg_col:
        return err("请填写分组字段和聚合列")
    try:
        result = state.engine.aggregate(
            state.current_df, group_by=group_by,
            agg_funcs={agg_col: agg_fn}
        )
        return ok(df_to_response(result))
    except Exception as e:
        return err(str(e))


@app.route("/api/storage/quality", methods=["POST"])
def api_quality():
    if state.current_df is None:
        return err("请先加载数据")
    report = state.engine.quality_check(state.current_df)
    return ok(report)


@app.route("/api/storage/tables")
def api_list_tables():
    tables = state.dw.list_tables()
    return ok([t.to_dict() for t in tables])


# ===========================================================================
# API: 模块3 - 数据治理与安全
# ===========================================================================
@app.route("/api/governance/catalog", methods=["GET"])
def api_catalog_search():
    keyword = request.args.get("keyword", "")
    results = state.meta_mgr.search(keyword=keyword)
    return ok([m.to_dict() for m in results])


@app.route("/api/governance/metadata", methods=["POST"])
def api_register_meta():
    data = request.json or {}
    cols = [ColumnMeta(name=c.strip()) for c in data.get("columns", "").split(",") if c.strip()]
    meta = TableMetadata(
        database=data.get("database", "default"),
        schema=data.get("schema", "public"),
        table_name=data.get("table_name", ""),
        description=data.get("description", ""),
        owner=data.get("owner", ""),
        layer=data.get("layer", "dwd"),
        columns=cols,
        row_count=len(state.current_df) if state.current_df is not None else 0,
    )
    state.meta_mgr.register(meta)
    return ok(message=f"已注册: {meta.database}.{meta.schema}.{meta.table_name}")


@app.route("/api/governance/lineage/add", methods=["POST"])
def api_add_lineage():
    data = request.json or {}
    source = data.get("source", "")
    target = data.get("target", "")
    transform = data.get("transform", "etl")
    state.lineage.add_edge(source, target, transform)
    return ok(message=f"血缘: {source} → {target}")


@app.route("/api/governance/lineage/trace", methods=["POST"])
def api_trace_lineage():
    data = request.json or {}
    table = data.get("table", "")
    direction = data.get("direction", "both")
    result = {"upstream": [], "downstream": []}
    if direction in ("up", "both"):
        result["upstream"] = state.lineage.trace_upstream(table)
    if direction in ("down", "both"):
        result["downstream"] = state.lineage.trace_downstream(table)
    return ok(result)


@app.route("/api/governance/lineage/all")
def api_all_lineage():
    return ok([e.to_dict() for e in state.lineage.list_all_edges()])


@app.route("/api/governance/user", methods=["POST"])
def api_create_user():
    data = request.json or {}
    username = data.get("username", "")
    roles = data.get("roles", "viewer")
    dept = data.get("department", "")
    state.ac.create_user(username, roles=[r.strip() for r in roles.split(",")], department=dept)
    return ok(message=f"已创建用户: {username}")


@app.route("/api/governance/permission/check", methods=["POST"])
def api_check_permission():
    data = request.json or {}
    username = data.get("username", "")
    perm = data.get("permission", "read")
    table = data.get("table", "")
    result = state.ac.check_permission(username, perm, table)
    return ok({"allowed": result})


@app.route("/api/governance/mask", methods=["POST"])
def api_mask_data():
    if state.current_df is None:
        return err("请先加载数据")
    data = request.json or {}
    col = data.get("column", "")
    strategy = data.get("strategy", "mask_all")
    state.masker.add_rule(col, strategy)
    result = state.masker.mask(state.current_df)
    return ok(df_to_response(result))


@app.route("/api/governance/audit")
def api_audit_log():
    entries = state.audit.query(limit=50)
    return ok([e.to_dict() for e in entries])


# ===========================================================================
# API: 模块4 - 数据服务化
# ===========================================================================
@app.route("/api/service/token/create", methods=["POST"])
def api_create_token():
    data = request.json or {}
    username = data.get("username", "")
    roles = data.get("roles", "viewer")
    token = state.token_mgr.create_token(username, roles=[r.strip() for r in roles.split(",")])
    return ok({"token": token})


@app.route("/api/service/token/verify", methods=["POST"])
def api_verify_token():
    data = request.json or {}
    token = data.get("token", "")
    try:
        payload = state.token_mgr.verify_token(token)
        return ok(payload)
    except Exception as e:
        return err(str(e))


@app.route("/api/service/catalog", methods=["GET"])
def api_svc_search():
    keyword = request.args.get("keyword", "")
    results = state.svc_catalog.search(keyword=keyword)
    return ok([s.to_dict() for s in results])


@app.route("/api/service/register", methods=["POST"])
def api_svc_register():
    data = request.json or {}
    state.svc_catalog.register_api(
        data.get("api_id", ""), data.get("name", ""),
        data.get("endpoint", ""), owner=data.get("owner", ""),
        tags=[t.strip() for t in data.get("tags", "").split(",") if t.strip()],
    )
    return ok(message="服务已注册")


# ===========================================================================
# API: 模块5 - 组织与团队
# ===========================================================================
@app.route("/api/org/teams")
def api_list_teams():
    return ok([t.to_dict() for t in state.team_mgr.list_teams()])


@app.route("/api/org/team/create", methods=["POST"])
def api_create_team():
    data = request.json or {}
    owner = data.get("owner", "")
    state.team_mgr.register_member(owner, owner)
    state.team_mgr.create_team(
        data.get("team_id", ""), data.get("name", ""),
        owner, data.get("description", ""),
    )
    return ok(message="团队已创建")


@app.route("/api/org/team/add_member", methods=["POST"])
def api_add_team_member():
    data = request.json or {}
    username = data.get("username", "")
    state.team_mgr.register_member(username, username)
    state.team_mgr.add_member(data.get("team_id", ""), username)
    return ok(message=f"{username} 已加入团队")


@app.route("/api/org/tasks")
def api_list_tasks():
    tasks = state.workflow.list_tasks()
    return ok([t.to_dict() for t in tasks])


@app.route("/api/org/task/create", methods=["POST"])
def api_create_task():
    data = request.json or {}
    task = state.workflow.create_task(
        data.get("name", ""), data.get("task_type", "data_publish"),
        creator=data.get("creator", ""), assignee=data.get("assignee", ""),
        description=data.get("description", ""),
    )
    return ok(task.to_dict())


@app.route("/api/org/task/approve", methods=["POST"])
def api_approve_task():
    data = request.json or {}
    try:
        state.workflow.approve(data.get("task_id", ""), data.get("approver", ""), data.get("comment", ""))
        return ok(message="审批通过")
    except Exception as e:
        return err(str(e))


@app.route("/api/org/task/execute", methods=["POST"])
def api_execute_task():
    data = request.json or {}
    try:
        result = state.workflow.execute(data.get("task_id", ""))
        return ok(result)
    except Exception as e:
        return err(str(e))


# ===========================================================================
# API: 模块6 - 性能优化
# ===========================================================================
@app.route("/api/perf/cache/set", methods=["POST"])
def api_cache_set():
    data = request.json or {}
    state.cache.set(data.get("key", ""), data.get("value", ""))
    return ok(message="已缓存")


@app.route("/api/perf/cache/get", methods=["POST"])
def api_cache_get():
    data = request.json or {}
    val = state.cache.get(data.get("key", ""))
    return ok({"value": val, "hit": val is not None})


@app.route("/api/perf/cache/stats")
def api_cache_stats():
    return ok(state.cache.stats)


@app.route("/api/perf/report")
def api_perf_report():
    return ok(state.monitor.report())


# ===========================================================================
# API: 报表平台
# ===========================================================================
@app.route("/api/report/list")
def api_report_list():
    """列出所有报表"""
    reports = []
    for rid, r in state.reports.items():
        reports.append({"report_id": rid, **r})
    return ok(reports)


@app.route("/api/report/create", methods=["POST"])
def api_report_create():
    """创建报表"""
    data = request.json or {}
    name = data.get("name", "").strip()
    rtype = data.get("type", "table")
    if not name:
        return err("请填写报表名称")

    report_id = f"RPT-{uuid.uuid4().hex[:8].upper()}"
    report = {
        "report_id": report_id,
        "name": name,
        "type": rtype,
        "description": data.get("description", ""),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "created_by": data.get("created_by", "web_user"),
        "status": "draft",
        "config": {
            "source_layer": data.get("source_layer", ""),
            "source_table": data.get("source_table", ""),
            "columns": [c.strip() for c in data.get("columns", "").split(",") if c.strip()],
            "group_by": data.get("group_by", ""),
            "agg_col": data.get("agg_col", ""),
            "agg_fn": data.get("agg_fn", "count"),
            "filters": data.get("filters", ""),
        },
        "data": None,
    }
    state.reports[report_id] = report
    state._save_reports()
    state.audit.log("web_user", "create_report", report_id, detail=f"name={name}")
    return ok(report, f"报表 [{name}] 已创建 (ID: {report_id})")


@app.route("/api/report/generate", methods=["POST"])
def api_report_generate():
    """生成报表数据"""
    data = request.json or {}
    report_id = data.get("report_id", "")
    report = state.reports.get(report_id)
    if not report:
        return err("报表不存在")

    rtype = report["type"]
    config = report.get("config", {})
    source_layer = config.get("source_layer", "")
    source_table = config.get("source_table", "")

    try:
        # 从数据仓库读取数据
        if source_layer and source_table:
            df = state.dw.read(source_layer, source_table)
        elif state.current_df is not None:
            df = state.current_df.copy()
        else:
            return err("报表无数据源，请先配置数据源或加载数据")

        # 列过滤
        cols = config.get("columns", [])
        if cols:
            valid_cols = [c for c in cols if c in df.columns]
            if valid_cols:
                df = df[valid_cols]

        # 聚合计算
        group_by = config.get("group_by", "")
        agg_col = config.get("agg_col", "")
        agg_fn = config.get("agg_fn", "count")

        if rtype == "summary":
            # 汇总报表
            summary = {
                "total_rows": len(df),
                "total_columns": len(df.columns),
                "columns": list(df.columns),
                "numeric_summary": {},
            }
            for col in df.select_dtypes(include="number").columns:
                summary["numeric_summary"][col] = {
                    "count": int(df[col].count()),
                    "mean": round(float(df[col].mean()), 2),
                    "min": round(float(df[col].min()), 2),
                    "max": round(float(df[col].max()), 2),
                    "sum": round(float(df[col].sum()), 2),
                }
            report["data"] = summary
            report["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            report["status"] = "generated"
            state._save_reports()
            return ok(report, "汇总报表已生成")

        elif rtype == "aggregate" and group_by and agg_col:
            # 聚合报表
            if agg_col in df.columns and group_by in df.columns:
                result = state.engine.aggregate(df, group_by=group_by, agg_funcs={agg_col: agg_fn})
                report["data"] = {
                    "columns": list(result.columns),
                    "data": result.fillna("").to_dict(orient="records"),
                    "shape": list(result.shape),
                }
                report["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                report["status"] = "generated"
                state._save_reports()
                return ok(report, f"聚合报表已生成: {len(result)} 行")
            else:
                return err(f"字段不存在: group_by={group_by}, agg_col={agg_col}")

        else:
            # 表格报表 - 直接展示数据
            max_rows = min(len(df), 1000)
            report["data"] = {
                "columns": list(df.columns),
                "data": df.head(max_rows).fillna("").to_dict(orient="records"),
                "shape": list(df.shape),
            }
            report["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            report["status"] = "generated"
            state._save_reports()
            return ok(report, f"表格报表已生成: {len(df)} 行")

    except Exception as e:
        return err(f"生成报表失败: {e}")


@app.route("/api/report/delete", methods=["POST"])
def api_report_delete():
    """删除报表"""
    data = request.json or {}
    report_id = data.get("report_id", "")
    if report_id in state.reports:
        name = state.reports[report_id].get("name", "")
        del state.reports[report_id]
        state._save_reports()
        return ok(message=f"报表 [{name}] 已删除")
    return err("报表不存在")


@app.route("/api/report/export", methods=["POST"])
def api_report_export():
    """导出报表"""
    data = request.json or {}
    report_id = data.get("report_id", "")
    fmt = data.get("format", "csv")
    report = state.reports.get(report_id)
    if not report:
        return err("报表不存在")
    rdata = report.get("data")
    if not rdata or "data" not in rdata:
        return err("报表尚未生成数据")

    df = pd.DataFrame(rdata["data"], columns=rdata["columns"])
    if fmt == "csv":
        csv_str = df.to_csv(index=False, encoding="utf-8")
        from flask import Response
        return Response(csv_str, mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment;filename={report.get('name','report')}.csv"})
    elif fmt == "json":
        json_str = df.to_json(orient="records", force_ascii=False, indent=2)
        from flask import Response
        return Response(json_str, mimetype="application/json",
                        headers={"Content-Disposition": f"attachment;filename={report.get('name','report')}.json"})
    return err("不支持的导出格式")


# ===========================================================================
# API: 调度任务
# ===========================================================================
@app.route("/api/schedule/list")
def api_schedule_list():
    """列出所有调度任务"""
    schedules = []
    for sid, s in state.schedules.items():
        schedules.append({"schedule_id": sid, **s})
    return ok(schedules)


@app.route("/api/schedule/create", methods=["POST"])
def api_schedule_create():
    """创建调度任务"""
    data = request.json or {}
    name = data.get("name", "").strip()
    task_type = data.get("task_type", "etl")
    interval_sec = int(data.get("interval_sec", 60))
    if not name:
        return err("请填写任务名称")

    schedule_id = f"SCH-{uuid.uuid4().hex[:8].upper()}"
    schedule = {
        "schedule_id": schedule_id,
        "name": name,
        "task_type": task_type,
        "interval_sec": interval_sec,
        "description": data.get("description", ""),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "created_by": data.get("created_by", "web_user"),
        "status": "stopped",  # stopped / running / paused
        "last_run": None,
        "next_run": None,
        "run_count": 0,
        "last_status": None,
        "last_error": None,
        "config": {
            # ETL 配置
            "source_layer": data.get("source_layer", ""),
            "source_table": data.get("source_table", ""),
            "target_layer": data.get("target_layer", ""),
            "target_table": data.get("target_table", ""),
            "etl_steps": data.get("etl_steps", []),  # [{type: "dedup"|"filter_null"|"...", params: {...}}]
            # 数据同步配置
            "datasource_name": data.get("datasource_name", ""),
            "query": data.get("query", ""),
            # 报表生成配置
            "report_id": data.get("report_id", ""),
        },
        "logs": [],
    }
    state.schedules[schedule_id] = schedule
    state._save_schedules()
    state.audit.log("web_user", "create_schedule", schedule_id, detail=f"name={name}, type={task_type}")
    return ok(schedule, f"调度任务 [{name}] 已创建 (ID: {schedule_id})")


@app.route("/api/schedule/start", methods=["POST"])
def api_schedule_start():
    """启动调度任务"""
    data = request.json or {}
    schedule_id = data.get("schedule_id", "")
    schedule = state.schedules.get(schedule_id)
    if not schedule:
        return err("调度任务不存在")
    if schedule["status"] == "running":
        return err("任务已在运行中")

    interval = schedule["interval_sec"]

    def _run_task():
        """执行调度任务"""
        sid = schedule_id
        s = state.schedules.get(sid)
        if not s or s["status"] != "running":
            return

        task_type = s["task_type"]
        config = s.get("config", {})
        log_entry = {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "running",
            "detail": "",
        }

        try:
            if task_type == "etl":
                # ETL 加工任务
                source_layer = config.get("source_layer", "")
                source_table = config.get("source_table", "")
                target_layer = config.get("target_layer", "")
                target_table = config.get("target_table", "")
                etl_steps = config.get("etl_steps", [])

                if not source_layer or not source_table:
                    raise Exception("未配置源表")

                df = state.dw.read(source_layer, source_table)
                original_rows = len(df)

                # 执行 ETL 步骤
                pipeline = ETLPipeline(f"Schedule_{s['name']}")
                for step in etl_steps:
                    step_type = step.get("type", "")
                    params = step.get("params", {})
                    if step_type == "dedup":
                        pipeline.add_transform("去重", ETLPipeline.deduplicate())
                    elif step_type == "filter_null":
                        cols = params.get("columns", [])
                        if cols:
                            pipeline.add_transform("去空值", ETLPipeline.filter_nulls(subset=cols))
                    elif step_type == "rename":
                        mappings = params.get("mappings", {})
                        if mappings:
                            pipeline.add_transform("重命名列", ETLPipeline.rename_columns(mappings))
                    elif step_type == "filter_rows":
                        col = params.get("column", "")
                        op = params.get("op", ">=")
                        val = params.get("value", 0)
                        if col:
                            def make_filter(c, o, v):
                                def fn(row):
                                    rv = row.get(c, 0)
                                    if o == ">=": return rv >= v
                                    elif o == "<=": return rv <= v
                                    elif o == "==": return rv == v
                                    elif o == "!=": return rv != v
                                    elif o == ">": return rv > v
                                    elif o == "<": return rv < v
                                    return True
                                return fn
                            pipeline.add_transform(f"过滤{col}", ETLPipeline.filter_rows(make_filter(col, op, val)))

                result_df, report = pipeline.run(df)

                # 写入目标表
                if target_layer and target_table:
                    state.dw.ingest(target_layer, target_table, result_df, description=f"调度任务 {s['name']} 产出")

                log_entry["status"] = "success"
                log_entry["detail"] = f"ETL: {original_rows}行 → {len(result_df)}行, 写入 {target_layer}.{target_table}"

            elif task_type == "data_sync":
                # 数据同步任务 (从数据源拉取数据)
                ds_name = config.get("datasource_name", "")
                query = config.get("query", "")
                ds = state.datasources.get(ds_name)
                if not ds:
                    raise Exception(f"数据源 [{ds_name}] 不存在")

                if ds["type"] == "database":
                    from sqlalchemy import create_engine, text as sql_text
                    url = build_sqlalchemy_url(ds)
                    engine = create_engine(url, pool_pre_ping=True)
                    if query:
                        df = pd.read_sql(query, engine)
                    else:
                        raise Exception("未配置查询SQL")
                    engine.dispose()

                    target_layer = config.get("target_layer", "ods")
                    target_table = config.get("target_table", ds_name)
                    state.dw.ingest(target_layer, target_table, df, description=f"同步自 {ds_name}")
                    log_entry["status"] = "success"
                    log_entry["detail"] = f"同步: {ds_name} → {target_layer}.{target_table}, {len(df)}行"
                else:
                    raise Exception(f"数据源类型 [{ds['type']}] 暂不支持自动同步")

            elif task_type == "report_gen":
                # 报表生成任务
                report_id = config.get("report_id", "")
                if not report_id or report_id not in state.reports:
                    raise Exception(f"报表 [{report_id}] 不存在")
                # 调用报表生成逻辑
                report = state.reports[report_id]
                rconfig = report.get("config", {})
                source_layer = rconfig.get("source_layer", "")
                source_table = rconfig.get("source_table", "")
                if source_layer and source_table:
                    df = state.dw.read(source_layer, source_table)
                    report["data"] = {
                        "columns": list(df.columns),
                        "data": df.head(1000).fillna("").to_dict(orient="records"),
                        "shape": list(df.shape),
                    }
                    report["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    report["status"] = "generated"
                    state._save_reports()
                    log_entry["status"] = "success"
                    log_entry["detail"] = f"报表 [{report.get('name')}] 已生成, {len(df)}行"
                else:
                    raise Exception("报表未配置数据源")

            elif task_type == "warehouse_promote":
                # 仓库层间流转
                source_layer = config.get("source_layer", "ods")
                source_table = config.get("source_table", "")
                if not source_table:
                    raise Exception("未配置源表")
                df = state.dw.promote(source_layer, source_table)
                target_layer = config.get("target_layer", "")
                log_entry["status"] = "success"
                log_entry["detail"] = f"流转: {source_layer}.{source_table} → {target_layer or 'next'}, {len(df)}行"

            else:
                log_entry["status"] = "error"
                log_entry["detail"] = f"未知任务类型: {task_type}"

        except Exception as e:
            log_entry["status"] = "error"
            log_entry["detail"] = str(e)
            s["last_error"] = str(e)

        # 更新调度任务状态
        s["last_run"] = log_entry["time"]
        s["run_count"] = s.get("run_count", 0) + 1
        s["last_status"] = log_entry["status"]
        s["logs"].insert(0, log_entry)
        s["logs"] = s["logs"][:50]  # 保留最近50条日志
        next_time = datetime.now() + timedelta(seconds=interval)
        s["next_run"] = next_time.strftime("%Y-%m-%d %H:%M:%S")
        state._save_schedules()

        # 重新调度
        if s["status"] == "running":
            timer = threading.Timer(interval, _run_task)
            timer.daemon = True
            state._schedule_timers[sid] = timer
            timer.start()

    schedule["status"] = "running"
    next_time = datetime.now() + timedelta(seconds=interval)
    schedule["next_run"] = next_time.strftime("%Y-%m-%d %H:%M:%S")
    state._save_schedules()

    # 首次执行
    timer = threading.Timer(interval, _run_task)
    timer.daemon = True
    state._schedule_timers[schedule_id] = timer
    timer.start()

    return ok(message=f"调度任务 [{schedule['name']}] 已启动，间隔 {interval} 秒")


@app.route("/api/schedule/stop", methods=["POST"])
def api_schedule_stop():
    """停止调度任务"""
    data = request.json or {}
    schedule_id = data.get("schedule_id", "")
    schedule = state.schedules.get(schedule_id)
    if not schedule:
        return err("调度任务不存在")

    # 取消定时器
    timer = state._schedule_timers.pop(schedule_id, None)
    if timer:
        timer.cancel()

    schedule["status"] = "stopped"
    schedule["next_run"] = None
    state._save_schedules()
    return ok(message=f"调度任务 [{schedule['name']}] 已停止")


@app.route("/api/schedule/run_now", methods=["POST"])
def api_schedule_run_now():
    """立即执行一次调度任务"""
    data = request.json or {}
    schedule_id = data.get("schedule_id", "")
    schedule = state.schedules.get(schedule_id)
    if not schedule:
        return err("调度任务不存在")

    task_type = schedule["task_type"]
    config = schedule.get("config", {})
    log_entry = {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": "running",
        "detail": "",
    }

    try:
        if task_type == "etl":
            source_layer = config.get("source_layer", "")
            source_table = config.get("source_table", "")
            target_layer = config.get("target_layer", "")
            target_table = config.get("target_table", "")
            etl_steps = config.get("etl_steps", [])
            if not source_layer or not source_table:
                raise Exception("未配置源表")
            df = state.dw.read(source_layer, source_table)
            original_rows = len(df)
            pipeline = ETLPipeline(f"Manual_{schedule['name']}")
            for step in etl_steps:
                step_type = step.get("type", "")
                params = step.get("params", {})
                if step_type == "dedup":
                    pipeline.add_transform("去重", ETLPipeline.deduplicate())
                elif step_type == "filter_null":
                    cols = params.get("columns", [])
                    if cols:
                        pipeline.add_transform("去空值", ETLPipeline.filter_nulls(subset=cols))
            result_df, report = pipeline.run(df)
            if target_layer and target_table:
                state.dw.ingest(target_layer, target_table, result_df, description=f"手动执行 {schedule['name']}")
            log_entry["status"] = "success"
            log_entry["detail"] = f"ETL: {original_rows}行 → {len(result_df)}行"

        elif task_type == "report_gen":
            report_id = config.get("report_id", "")
            if report_id in state.reports:
                r = state.reports[report_id]
                rconfig = r.get("config", {})
                sl = rconfig.get("source_layer", "")
                st = rconfig.get("source_table", "")
                if sl and st:
                    df = state.dw.read(sl, st)
                    r["data"] = {"columns": list(df.columns), "data": df.head(1000).fillna("").to_dict(orient="records"), "shape": list(df.shape)}
                    r["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    r["status"] = "generated"
                    state._save_reports()
                    log_entry["status"] = "success"
                    log_entry["detail"] = f"报表 [{r.get('name')}] 已生成"
                else:
                    raise Exception("报表未配置数据源")
            else:
                raise Exception("报表不存在")
        else:
            log_entry["status"] = "success"
            log_entry["detail"] = f"任务类型 {task_type} 已执行"

    except Exception as e:
        log_entry["status"] = "error"
        log_entry["detail"] = str(e)
        schedule["last_error"] = str(e)

    schedule["last_run"] = log_entry["time"]
    schedule["run_count"] = schedule.get("run_count", 0) + 1
    schedule["last_status"] = log_entry["status"]
    schedule["logs"].insert(0, log_entry)
    schedule["logs"] = schedule["logs"][:50]
    state._save_schedules()

    return ok(log_entry, f"执行完成: {log_entry['detail']}")


@app.route("/api/schedule/delete", methods=["POST"])
def api_schedule_delete():
    """删除调度任务"""
    data = request.json or {}
    schedule_id = data.get("schedule_id", "")
    schedule = state.schedules.get(schedule_id)
    if not schedule:
        return err("调度任务不存在")
    if schedule["status"] == "running":
        timer = state._schedule_timers.pop(schedule_id, None)
        if timer:
            timer.cancel()
    name = schedule.get("name", "")
    del state.schedules[schedule_id]
    state._schedule_timers.pop(schedule_id, None)
    state._save_schedules()
    return ok(message=f"调度任务 [{name}] 已删除")


@app.route("/api/schedule/logs", methods=["POST"])
def api_schedule_logs():
    """获取调度任务日志"""
    data = request.json or {}
    schedule_id = data.get("schedule_id", "")
    schedule = state.schedules.get(schedule_id)
    if not schedule:
        return err("调度任务不存在")
    return ok(schedule.get("logs", []))


# ===========================================================================
# 启动
# ===========================================================================
if __name__ == "__main__":
    print("=" * 50)
    print("  监管报送 Web 应用启动中...")
    print("  浏览器打开: http://localhost:5000")
    print("=" * 50)
    app.run(host="0.0.0.0", port=5000, debug=True)
