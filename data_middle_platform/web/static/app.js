// 数据中台 Web 前端逻辑
// ===========================================================================

// 通用 API 调用
async function api(url, method = "GET", body = null) {
  const opts = { method, headers: {} };
  if (body && method !== "GET") {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const resp = await fetch(url, opts);
  const ct = resp.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    return await resp.json();
  }
  return resp;
}

// Toast 通知
function toast(msg, type = "info") {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = `toast show ${type}`;
  setTimeout(() => el.className = "toast", 3000);
}

// 渲染表格
function renderTable(container, data) {
  if (!data || !data.columns || data.data.length === 0) {
    container.innerHTML = '<p class="hint">暂无数据</p>';
    return;
  }
  let html = '<table><thead><tr>';
  data.columns.forEach(c => html += `<th>${c}</th>`);
  html += '</tr></thead><tbody>';
  data.data.forEach(row => {
    html += '<tr>';
    data.columns.forEach(c => html += `<td>${row[c] ?? ''}</td>`);
    html += '</tr>';
  });
  html += '</tbody></table>';
  if (data.shape) html += `<p class="hint" style="margin-top:6px">${data.shape[0]} 行 × ${data.shape[1]} 列</p>`;
  container.innerHTML = html;
}

// 渲染列表
function renderList(items, fields) {
  if (!items || items.length === 0) return '<p class="hint">无结果</p>';
  let html = '<ul class="info-list">';
  items.forEach(item => {
    html += '<li>';
    fields.forEach(f => {
      const val = item[f.key] ?? '';
      html += `<span style="margin-right:12px"><b>${f.label}:</b> ${val}</span>`;
    });
    html += '</li>';
  });
  return html + '</ul>';
}

// ===========================================================================
// 标签页切换
// ===========================================================================
// 一级菜单分组展开/收起
document.querySelectorAll(".nav-group-header").forEach(header => {
  header.addEventListener("click", () => {
    const subList = header.nextElementSibling;
    const isExpanded = header.classList.contains("expanded");
    if (isExpanded) {
      header.classList.remove("expanded", "active");
      subList.classList.remove("open");
    } else {
      header.classList.add("expanded", "active");
      subList.classList.add("open");
    }
  });
});

// 子菜单点击切换
document.querySelectorAll(".nav-sub-item").forEach(item => {
  item.addEventListener("click", () => {
    // 清除所有子菜单 active
    document.querySelectorAll(".nav-sub-item").forEach(i => i.classList.remove("active"));
    item.classList.add("active");
    // 清除所有标签页 active
    document.querySelectorAll(".tab-content").forEach(t => t.classList.remove("active"));
    const tab = document.getElementById("tab-" + item.dataset.tab);
    if (tab) tab.classList.add("active");
    // 父级分组高亮
    const parentGroup = item.closest(".nav-group");
    if (parentGroup) {
      const gh = parentGroup.querySelector(".nav-group-header");
      if (gh && !gh.classList.contains("expanded")) {
        gh.classList.add("expanded", "active");
        parentGroup.querySelector(".nav-sub-list").classList.add("open");
      }
    }
    // 切换时刷新数据
    if (item.dataset.tab === "dashboard") refreshDashboard();
    if (item.dataset.tab === "storage") loadWarehouseTables();
    if (item.dataset.tab === "organization") { loadTeams(); loadTasks(); }
    if (item.dataset.tab === "performance") { loadCacheStats(); loadPerfReport(); }
    if (item.dataset.tab === "report") loadReports();
    if (item.dataset.tab === "schedule") { loadSchedules(); refreshScheduleDsOptions(); }
  });
});

// ===========================================================================
// 仪表盘
// ===========================================================================
async function refreshDashboard() {
  const resp = await api("/api/status");
  if (resp.code !== 200) return;
  const d = resp.data;
  document.getElementById("data-status").textContent = d.has_data ? `数据: ${d.data_name} (${d.data_shape[0]}×${d.data_shape[1]})` : "暂无数据";
  document.getElementById("table-count").textContent = `仓库: ${d.warehouse_tables} 表`;
  const hitRate = d.cache_stats ? (d.cache_stats.hit_rate * 100).toFixed(1) + "%" : "--";
  document.getElementById("cache-hit").textContent = `缓存命中率: ${hitRate}`;

  document.getElementById("dash-data-info").innerHTML = d.has_data
    ? `<p><b>${d.data_name}</b></p><p>${d.data_shape[0]} 行 × ${d.data_shape[1]} 列</p>`
    : "暂无数据，请先导入或生成数据";
  document.getElementById("dash-warehouse").innerHTML = `<p>数据仓库表数: <b>${d.warehouse_tables}</b></p>`;
  document.getElementById("dash-cache").innerHTML = d.cache_stats
    ? `<p>大小: ${d.cache_stats.size}/${d.cache_stats.max_size}</p><p>命中率: ${(d.cache_stats.hit_rate*100).toFixed(1)}%</p>`
    : "--";
  const perf = d.perf_report;
  document.getElementById("dash-perf").innerHTML = perf
    ? `<p>慢操作: ${perf.slow_query_count}</p><p>指标数: ${Object.keys(perf.metrics.histograms || {}).length}</p>`
    : "--";
}

// ===========================================================================
// 模块1: 数据采集 - 数据源管理
// ===========================================================================

// 切换数据源类型表单
function toggleDsForm() {
  const type = document.getElementById("ds-type").value;
  document.querySelectorAll(".ds-form").forEach(f => f.style.display = "none");
  const form = document.getElementById("ds-form-" + type);
  if (form) form.style.display = "block";
}

// 添加数据源
let editingDatasourceName = null;

async function addDatasource() {
  const name = document.getElementById("ds-name").value.trim();
  const type = document.getElementById("ds-type").value;
  const desc = document.getElementById("ds-desc").value;
  if (!name) return toast("请填写数据源名称", "error");

  const body = { name, type, description: desc };

  if (type === "database") {
    body.driver = document.getElementById("ds-driver").value;
    body.host = document.getElementById("ds-host").value;
    body.port = document.getElementById("ds-port").value;
    body.user = document.getElementById("ds-user").value;
    body.password = document.getElementById("ds-password").value;
    body.database = document.getElementById("ds-database").value;
  } else if (type === "api") {
    body.base_url = document.getElementById("ds-base-url").value;
    body.endpoint = document.getElementById("ds-endpoint").value;
    body.api_key = document.getElementById("ds-api-key").value;
    body.data_key = document.getElementById("ds-data-key").value;
  } else if (type === "file_url") {
    body.url = document.getElementById("ds-url").value;
    body.file_type = document.getElementById("ds-url-type").value;
  } else if (type === "local_file") {
    body.file_path = document.getElementById("ds-file-path").value;
    body.file_type = document.getElementById("ds-local-type").value;
  } else if (type === "kafka") {
    body.bootstrap_servers = document.getElementById("ds-kafka-servers").value;
    body.topic = document.getElementById("ds-kafka-topic").value;
    body.group_id = document.getElementById("ds-kafka-group").value;
  }

  let resp;
  if (editingDatasourceName) {
    body.old_name = editingDatasourceName;
    resp = await api("/api/datasource/update", "POST", body);
  } else {
    resp = await api("/api/datasource/add", "POST", body);
  }
  toast(resp.message, resp.code === 200 ? "success" : "error");
  if (resp.code === 200) {
    resetDatasourceForm();
    loadDatasources();
  }
}

// 编辑数据源 - 回填表单
async function editDatasource(name) {
  const resp = await api("/api/datasource/list");
  const list = resp.data || [];
  const ds = list.find(d => d.name === name);
  if (!ds) return toast("数据源不存在", "error");

  // 记录正在编辑的数据源名称
  editingDatasourceName = name;

  // 回填通用字段
  document.getElementById("ds-name").value = ds.name;
  document.getElementById("ds-type").value = ds.type;
  document.getElementById("ds-desc").value = ds.description || "";

  // 显示对应类型的配置表单
  toggleDsForm();

  // 回填类型相关字段
  if (ds.type === "database") {
    document.getElementById("ds-driver").value = ds.driver || "sqlite";
    document.getElementById("ds-host").value = ds.host || "localhost";
    document.getElementById("ds-port").value = ds.port || "3306";
    document.getElementById("ds-user").value = ds.user || "";
    document.getElementById("ds-password").value = ds.password || "";
    document.getElementById("ds-database").value = ds.database || "";
  } else if (ds.type === "api") {
    document.getElementById("ds-base-url").value = ds.base_url || "";
    document.getElementById("ds-endpoint").value = ds.endpoint || "";
    document.getElementById("ds-api-key").value = ds.api_key || "";
    document.getElementById("ds-data-key").value = ds.data_key || "";
  } else if (ds.type === "file_url") {
    document.getElementById("ds-url").value = ds.url || "";
    document.getElementById("ds-url-type").value = ds.file_type || "csv";
  } else if (ds.type === "local_file") {
    document.getElementById("ds-file-path").value = ds.file_path || "";
    document.getElementById("ds-local-type").value = ds.file_type || "csv";
  } else if (ds.type === "kafka") {
    document.getElementById("ds-kafka-servers").value = ds.bootstrap_servers || "localhost:9092";
    document.getElementById("ds-kafka-topic").value = ds.topic || "";
    document.getElementById("ds-kafka-group").value = ds.group_id || "data_platform_group";
  }

  // 切换按钮为编辑模式
  const btn = document.querySelector('[onclick="addDatasource()"]');
  if (btn) {
    btn.textContent = "保存修改";
    btn.classList.add("btn-warning");
  }

  // 插入取消按钮
  const formHeader = btn.parentElement;
  let cancelBtn = document.getElementById("btn-cancel-edit");
  if (!cancelBtn) {
    cancelBtn = document.createElement("button");
    cancelBtn.id = "btn-cancel-edit";
    cancelBtn.className = "btn";
    cancelBtn.textContent = "取消编辑";
    cancelBtn.onclick = resetDatasourceForm;
    formHeader.appendChild(cancelBtn);
  }
  cancelBtn.style.display = "";

  toast(`正在编辑数据源 [${name}]`, "info");
}

// 重置数据源表单
function resetDatasourceForm() {
  editingDatasourceName = null;
  document.getElementById("ds-name").value = "";
  document.getElementById("ds-desc").value = "";
  document.getElementById("ds-type").value = "database";

  // 清空各表单字段
  document.getElementById("ds-driver").value = "sqlite";
  document.getElementById("ds-host").value = "localhost";
  document.getElementById("ds-port").value = "3306";
  document.getElementById("ds-user").value = "root";
  document.getElementById("ds-password").value = "";
  document.getElementById("ds-database").value = "";
  document.getElementById("ds-base-url").value = "";
  document.getElementById("ds-endpoint").value = "";
  document.getElementById("ds-api-key").value = "";
  document.getElementById("ds-data-key").value = "";
  document.getElementById("ds-url").value = "";
  document.getElementById("ds-url-type").value = "csv";
  document.getElementById("ds-file-path").value = "";
  document.getElementById("ds-local-type").value = "csv";
  document.getElementById("ds-kafka-servers").value = "localhost:9092";
  document.getElementById("ds-kafka-topic").value = "";
  document.getElementById("ds-kafka-group").value = "data_platform_group";

  // 隐藏所有类型表单
  document.querySelectorAll(".ds-form").forEach(f => f.style.display = "none");

  // 恢复按钮
  const btn = document.querySelector('[onclick="addDatasource()"]');
  if (btn) {
    btn.textContent = "添加数据源";
    btn.classList.remove("btn-warning");
  }
  const cancelBtn = document.getElementById("btn-cancel-edit");
  if (cancelBtn) cancelBtn.style.display = "none";
}

// 加载数据源列表
async function loadDatasources() {
  const resp = await api("/api/datasource/list");
  const list = resp.data || [];
  const pullSelect = document.getElementById("pull-source");

  if (list.length === 0) {
    document.getElementById("ds-list").innerHTML = '<p class="hint">暂无数据源，请先添加</p>';
    pullSelect.innerHTML = '<option value="">无数据源</option>';
    return;
  }

  // 渲染列表
  let html = '<table><thead><tr><th>名称</th><th>类型</th><th>描述</th><th>状态</th><th>操作</th></tr></thead><tbody>';
  const typeLabels = { database: "数据库", api: "REST API", file_url: "远程文件", local_file: "本地文件", kafka: "Kafka" };
  list.forEach(ds => {
    const statusIcon = ds.status === "connected" ? "✅" : ds.status === "failed" ? "❌" : "⚪";
    const lastTest = ds.last_test ? `<br><span class="hint">${ds.last_test}</span>` : "";
    html += `<tr>
      <td><b>${ds.name}</b></td>
      <td>${typeLabels[ds.type] || ds.type}</td>
      <td>${ds.description || "-"}</td>
      <td>${statusIcon} ${ds.status || "unknown"}${lastTest}</td>
      <td>
        <button class="btn btn-sm btn-primary" onclick="testDatasource('${ds.name}')">测试</button>
        <button class="btn btn-sm" onclick="editDatasource('${ds.name}')">编辑</button>
        <button class="btn btn-sm" onclick="deleteDatasource('${ds.name}')">删除</button>
      </td>
    </tr>`;
  });
  html += '</tbody></table>';
  document.getElementById("ds-list").innerHTML = html;

  // 更新采集下拉框
  pullSelect.innerHTML = '<option value="">-- 选择数据源 --</option>';
  list.forEach(ds => {
    pullSelect.innerHTML += `<option value="${ds.name}" data-type="${ds.type}">${ds.name} (${typeLabels[ds.type] || ds.type})</option>`;
  });
}

// 测试数据源连接
async function testDatasource(name) {
  toast("正在测试连接...", "info");
  const resp = await api("/api/datasource/test", "POST", { name });
  if (resp.code === 200) {
    const d = resp.data;
    if (d.success) {
      toast(d.message, "success");
      if (d.detail) {
        document.getElementById("ds-list").insertAdjacentHTML("afterend",
          `<div class="card-body" style="background:#f0fdf4;border-radius:4px;margin-top:8px;font-size:12px"><b>详情:</b> ${d.detail}</div>`);
      }
    } else {
      toast(d.message, "error");
    }
    loadDatasources();
  } else {
    toast(resp.message, "error");
  }
}

// 删除数据源
async function deleteDatasource(name) {
  if (!confirm(`确认删除数据源 [${name}]?`)) return;
  const resp = await api("/api/datasource/delete", "POST", { name });
  toast(resp.message, resp.code === 200 ? "success" : "error");
  loadDatasources();
}

// 从数据源采集数据
async function pullData() {
  const name = document.getElementById("pull-source").value;
  if (!name) return toast("请选择数据源", "error");

  const body = { name };
  const sel = document.getElementById("pull-source");
  const opt = sel.options[sel.selectedIndex];
  const dsType = opt?.dataset?.type || "";

  // 数据库类型需要 SQL 或表名
  if (dsType === "database") {
    const query = document.getElementById("pull-query").value.trim();
    if (!query) return toast("请填写 SQL 查询或表名", "error");
    if (query.toUpperCase().startsWith("SELECT")) {
      body.query = query;
    } else {
      body.table = query;
    }
  }

  toast("正在采集数据...", "info");
  const resp = await api("/api/datasource/pull", "POST", body);
  if (resp.code === 200) {
    toast(resp.message, "success");
    renderTable(document.getElementById("data-preview"), resp.data);
    refreshDashboard();
  } else {
    toast(resp.message, "error");
  }
}

// 查看数据库表列表
async function loadDsTables() {
  const name = document.getElementById("pull-source").value;
  if (!name) return toast("请选择数据源", "error");
  const resp = await api("/api/datasource/tables", "POST", { name });
  if (resp.code === 200 && Array.isArray(resp.data)) {
    if (resp.data.length === 0) {
      document.getElementById("pull-tables").innerHTML = '<p class="hint">未发现表</p>';
    } else {
      let html = '<p><b>可用表:</b></p><div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:4px">';
      resp.data.forEach(t => {
        html += `<button class="btn btn-sm" onclick="document.getElementById('pull-query').value='${t}';toast('已填入表名','info')">${t}</button>`;
      });
      html += '</div>';
      document.getElementById("pull-tables").innerHTML = html;
    }
  } else {
    document.getElementById("pull-tables").innerHTML = `<p class="hint">${resp.message || "无法获取表列表"}</p>`;
  }
}

// 监听数据源选择变化，显示/隐藏 SQL 输入框
document.getElementById("pull-source")?.addEventListener("change", function() {
  const opt = this.options[this.selectedIndex];
  const dsType = opt?.dataset?.type || "";
  document.getElementById("pull-query-box").style.display = dsType === "database" ? "block" : "none";
});

// 初始化时加载数据源列表
loadDatasources();
toggleDsForm();
loadExtractMappings();

// ===========================================================================
// 抽取映射配置
// ===========================================================================
function toggleExtractForm(show) {
  const form = document.getElementById("extract-form");
  form.style.display = show ? "block" : "none";
  if (show) {
    // 填充数据源下拉
    const sel = document.getElementById("ext-ds");
    sel.innerHTML = '<option value="">-- 选择数据源 --</option>';
    api("/api/datasource/list").then(resp => {
      (resp.data || []).forEach(ds => {
        if (ds.type === "database") {
          sel.innerHTML += `<option value="${ds.name}">${ds.name}</option>`;
        }
      });
    });
  }
}

async function saveExtractMapping() {
  const idx = parseInt(document.getElementById("ext-edit-idx").value);
  const body = {
    name: document.getElementById("ext-name").value.trim(),
    datasource: document.getElementById("ext-ds").value,
    layer: document.getElementById("ext-layer").value,
    src_table: document.getElementById("ext-src-table").value.trim(),
    sql: document.getElementById("ext-sql").value.trim(),
    target_table: document.getElementById("ext-target-table").value.trim(),
    description: document.getElementById("ext-desc").value.trim(),
  };
  if (!body.name) return toast("请填写映射名称", "error");
  if (!body.datasource) return toast("请选择数据源", "error");
  if (!body.src_table && !body.sql) return toast("请填写源表或抽取SQL", "error");
  if (!body.target_table) return toast("请填写目的表名", "error");

  let resp;
  if (idx >= 0) {
    body.index = idx;
    resp = await api("/api/extract/update", "POST", body);
  } else {
    resp = await api("/api/extract/add", "POST", body);
  }
  toast(resp.message, resp.code === 200 ? "success" : "error");
  if (resp.code === 200) {
    toggleExtractForm(false);
    loadExtractMappings();
  }
}

async function loadExtractMappings() {
  const resp = await api("/api/extract/list");
  const list = resp.data || [];
  if (list.length === 0) {
    document.getElementById("extract-list").innerHTML = '<p class="hint">暂无抽取映射配置</p>';
    return;
  }
  const layerLabels = { ods: "ODS", dwd: "DWD", dws: "DWS", ads: "ADS" };
  let html = '<table><thead><tr><th>映射名称</th><th>数据源</th><th>源表/SQL</th><th>目的层</th><th>目的表</th><th>状态</th><th>操作</th></tr></thead><tbody>';
  list.forEach((m, i) => {
    const src = m.sql ? `<span title="${m.sql}">${m.sql.substring(0, 30)}...</span>` : m.src_table;
    const status = m.last_status === "success" ? "✅" : m.last_status === "failed" ? "❌" : "⚪";
    const lastRun = m.last_run ? `<br><span class="hint">${m.last_run}</span>` : "";
    html += `<tr>
      <td><b>${m.name}</b>${m.description ? `<br><span class="hint">${m.description}</span>` : ""}</td>
      <td>${m.datasource}</td>
      <td>${src}</td>
      <td>${layerLabels[m.layer] || m.layer}</td>
      <td>${m.target_table}</td>
      <td>${status} ${m.last_status || "未执行"}${lastRun}</td>
      <td>
        <button class="btn btn-sm btn-primary" onclick="executeExtract(${i})">执行</button>
        <button class="btn btn-sm" onclick="editExtract(${i})">编辑</button>
        <button class="btn btn-sm" onclick="deleteExtract(${i})">删除</button>
      </td>
    </tr>`;
  });
  html += '</tbody></table>';
  document.getElementById("extract-list").innerHTML = html;
}

async function editExtract(idx) {
  const resp = await api("/api/extract/list");
  const m = (resp.data || [])[idx];
  if (!m) return toast("映射不存在", "error");
  toggleExtractForm(true);
  document.getElementById("ext-edit-idx").value = idx;
  document.getElementById("ext-name").value = m.name;
  document.getElementById("ext-desc").value = m.description || "";
  // 填充数据源下拉
  const sel = document.getElementById("ext-ds");
  sel.innerHTML = '<option value="">-- 选择数据源 --</option>';
  const dsResp = await api("/api/datasource/list");
  (dsResp.data || []).forEach(ds => {
    if (ds.type === "database") {
      sel.innerHTML += `<option value="${ds.name}" ${ds.name === m.datasource ? "selected" : ""}>${ds.name}</option>`;
    }
  });
  document.getElementById("ext-layer").value = m.layer || "ods";
  document.getElementById("ext-src-table").value = m.src_table || "";
  document.getElementById("ext-sql").value = m.sql || "";
  document.getElementById("ext-target-table").value = m.target_table || "";
  toast(`正在编辑映射 [${m.name}]`, "info");
}

async function executeExtract(idx) {
  toast("正在执行抽取...", "info");
  const resp = await api("/api/extract/execute", "POST", { index: idx });
  if (resp.code === 200) {
    toast(resp.message, "success");
    refreshDashboard();
  } else {
    toast(resp.message, "error");
  }
  loadExtractMappings();
}

async function deleteExtract(idx) {
  if (!confirm("确认删除该抽取映射?")) return;
  const resp = await api("/api/extract/delete", "POST", { index: idx });
  toast(resp.message, resp.code === 200 ? "success" : "error");
  loadExtractMappings();
}

// ===========================================================================
// 模块1: 数据采集 - 文件上传 & ETL
// ===========================================================================
// 文件上传
const uploadZone = document.getElementById("upload-zone");
const fileInput = document.getElementById("file-input");

uploadZone.addEventListener("click", () => fileInput.click());
uploadZone.addEventListener("dragover", e => { e.preventDefault(); uploadZone.classList.add("dragover"); });
uploadZone.addEventListener("dragleave", () => uploadZone.classList.remove("dragover"));
uploadZone.addEventListener("drop", e => {
  e.preventDefault();
  uploadZone.classList.remove("dragover");
  if (e.dataTransfer.files.length) uploadFile(e.dataTransfer.files[0]);
});
fileInput.addEventListener("change", () => { if (fileInput.files.length) uploadFile(fileInput.files[0]); });

async function uploadFile(file) {
  const fd = new FormData();
  fd.append("file", file);
  const resp = await fetch("/api/ingest/upload", { method: "POST", body: fd });
  const data = await resp.json();
  if (data.code === 200) {
    toast(data.message, "success");
    renderTable(document.getElementById("data-preview"), data.data);
    refreshDashboard();
  } else {
    toast(data.message, "error");
  }
}

async function generateData() {
  const rows = parseInt(document.getElementById("gen-rows").value) || 100;
  const resp = await api("/api/ingest/generate", "POST", { rows });
  if (resp.code === 200) {
    toast(resp.message, "success");
    renderTable(document.getElementById("data-preview"), resp.data);
    refreshDashboard();
  } else {
    toast(resp.message, "error");
  }
}

async function runETL() {
  const body = {
    dedup: document.getElementById("etl-dedup").checked,
    null_cols: document.getElementById("etl-null-cols").value,
    min_age: document.getElementById("etl-min-age").value,
  };
  const resp = await api("/api/ingest/etl", "POST", body);
  if (resp.code === 200) {
    toast("ETL 完成", "success");
    renderTable(document.getElementById("data-preview"), resp.data.df);
    let stepsHtml = '<p><b>执行步骤:</b></p><ul class="info-list">';
    resp.data.steps.forEach(s => {
      stepsHtml += `<li>${s.name}: ${s.rows_in} → ${s.rows_out} 行 (${s.status})</li>`;
    });
    stepsHtml += `</ul><p>总耗时: ${resp.data.total_duration}s</p>`;
    document.getElementById("data-preview").insertAdjacentHTML("afterend", `<div class="card-body">${stepsHtml}</div>`);
    refreshDashboard();
  } else {
    toast(resp.message, "error");
  }
}

function exportData(fmt) {
  const a = document.createElement("a");
  a.href = "#";
  fetch("/api/ingest/export", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ format: fmt }),
  }).then(r => r.blob()).then(blob => {
    const url = URL.createObjectURL(blob);
    a.href = url;
    a.download = `export.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  });
}

// ===========================================================================
// 模块2: 存储计算
// ===========================================================================
async function writeWarehouse() {
  const body = {
    layer: document.getElementById("sw-layer").value,
    table: document.getElementById("sw-table").value,
    description: document.getElementById("sw-desc").value,
  };
  if (!body.table) return toast("请填写表名", "error");
  const resp = await api("/api/storage/write", "POST", body);
  toast(resp.message, resp.code === 200 ? "success" : "error");
  loadWarehouseTables();
  refreshDashboard();
}

async function readWarehouse() {
  const body = {
    layer: document.getElementById("sr-layer").value,
    table: document.getElementById("sr-table").value,
  };
  if (!body.table) return toast("请填写表名", "error");
  const resp = await api("/api/storage/read", "POST", body);
  if (resp.code === 200) {
    renderTable(document.getElementById("storage-preview"), resp.data);
    toast("读取成功", "success");
  } else {
    toast(resp.message, "error");
  }
}

async function promoteLayer() {
  const body = {
    layer: document.getElementById("sr-layer").value,
    table: document.getElementById("sr-table").value,
  };
  if (!body.table) return toast("请填写表名", "error");
  const resp = await api("/api/storage/promote", "POST", body);
  toast(resp.message, resp.code === 200 ? "success" : "error");
  loadWarehouseTables();
}

async function runAggregate() {
  const body = {
    group_by: document.getElementById("agg-group").value,
    agg_col: document.getElementById("agg-col").value,
    agg_fn: document.getElementById("agg-fn").value,
  };
  const resp = await api("/api/storage/aggregate", "POST", body);
  if (resp.code === 200) {
    renderTable(document.getElementById("storage-preview"), resp.data);
    toast("聚合完成", "success");
  } else {
    toast(resp.message, "error");
  }
}

async function runQuality() {
  const resp = await api("/api/storage/quality", "POST");
  if (resp.code === 200) {
    const d = resp.data;
    let html = `<p>总行数: ${d.total_rows}, 重复行: ${d.duplicated_rows}</p>`;
    if (d.violations.length > 0) {
      html += '<p style="color:var(--danger)"><b>违规:</b></p><ul>';
      d.violations.forEach(v => html += `<li style="color:var(--danger)">${v}</li>`);
      html += '</ul>';
    } else {
      html += '<p style="color:var(--success)">✓ 无违规</p>';
    }
    document.getElementById("quality-result").innerHTML = html;
  } else {
    toast(resp.message, "error");
  }
}

async function loadWarehouseTables() {
  const resp = await api("/api/storage/tables");
  if (resp.code === 200 && resp.data.length > 0) {
    document.getElementById("warehouse-tables").innerHTML = renderList(resp.data, [
      { key: "layer", label: "层" },
      { key: "name", label: "表名" },
      { key: "row_count", label: "行数" },
      { key: "description", label: "描述" },
    ]);
  } else {
    document.getElementById("warehouse-tables").innerHTML = '<p class="hint">暂无表</p>';
  }
}

// ===========================================================================
// 模块3: 治理安全
// ===========================================================================
async function searchCatalog() {
  const keyword = document.getElementById("catalog-keyword").value;
  const resp = await api(`/api/governance/catalog?keyword=${keyword}`);
  if (resp.code === 200) {
    document.getElementById("catalog-result").innerHTML = renderList(resp.data, [
      { key: "table_name", label: "表名" },
      { key: "description", label: "描述" },
      { key: "owner", label: "负责人" },
      { key: "layer", label: "层" },
    ]);
  }
}

async function registerMeta() {
  const body = {
    database: document.getElementById("meta-db").value,
    schema: document.getElementById("meta-schema").value,
    table_name: document.getElementById("meta-table").value,
    description: document.getElementById("meta-desc").value,
    owner: document.getElementById("meta-owner").value,
    columns: document.getElementById("meta-cols").value,
  };
  const resp = await api("/api/governance/metadata", "POST", body);
  toast(resp.message, resp.code === 200 ? "success" : "error");
}

async function addLineage() {
  const body = {
    source: document.getElementById("lin-source").value,
    target: document.getElementById("lin-target").value,
    transform: document.getElementById("lin-transform").value,
  };
  const resp = await api("/api/governance/lineage/add", "POST", body);
  toast(resp.message, resp.code === 200 ? "success" : "error");
}

async function traceLineage(direction) {
  const table = document.getElementById("lin-trace-table").value;
  if (!table) return toast("请输入表名", "error");
  const resp = await api("/api/governance/lineage/trace", "POST", { table, direction });
  if (resp.code === 200) {
    let html = '';
    if (resp.data.upstream.length > 0) {
      html += '<p><b>↑ 上游:</b></p><ul class="info-list">';
      resp.data.upstream.forEach(u => html += `<li>${" ".repeat(u.depth)}← ${u.table} (${u.transform_type})</li>`);
      html += '</ul>';
    }
    if (resp.data.downstream.length > 0) {
      html += '<p><b>↓ 下游:</b></p><ul class="info-list">';
      resp.data.downstream.forEach(d => html += `<li>${" ".repeat(d.depth)}→ ${d.table} (${d.transform_type})</li>`);
      html += '</ul>';
    }
    if (!html) html = '<p class="hint">无血缘关系</p>';
    document.getElementById("lineage-result").innerHTML = html;
  }
}

async function createUser() {
  const body = {
    username: document.getElementById("perm-user").value,
    roles: document.getElementById("perm-roles").value,
  };
  const resp = await api("/api/governance/user", "POST", body);
  toast(resp.message, resp.code === 200 ? "success" : "error");
}

async function checkPermission() {
  const body = {
    username: document.getElementById("perm-user").value,
    permission: document.getElementById("perm-check-type").value,
    table: document.getElementById("perm-check-table").value,
  };
  const resp = await api("/api/governance/permission/check", "POST", body);
  if (resp.code === 200) {
    const allowed = resp.data.allowed;
    document.getElementById("perm-result").innerHTML = allowed
      ? '<p style="color:var(--success)">✓ 允许</p>'
      : '<p style="color:var(--danger)">✗ 拒绝</p>';
  }
}

async function maskData() {
  const body = {
    column: document.getElementById("mask-col").value,
    strategy: document.getElementById("mask-strategy").value,
  };
  const resp = await api("/api/governance/mask", "POST", body);
  if (resp.code === 200) {
    renderTable(document.getElementById("data-preview"), resp.data);
    toast("脱敏完成", "success");
  } else {
    toast(resp.message, "error");
  }
}

async function viewAudit() {
  const resp = await api("/api/governance/audit");
  if (resp.code === 200 && resp.data.length > 0) {
    document.getElementById("audit-result").innerHTML = renderList(resp.data, [
      { key: "timestamp", label: "时间" },
      { key: "user", label: "用户" },
      { key: "action", label: "操作" },
      { key: "resource", label: "资源" },
    ]);
  } else {
    document.getElementById("audit-result").innerHTML = '<p class="hint">暂无审计日志</p>';
  }
}

// ===========================================================================
// 模块4: 数据服务
// ===========================================================================
async function createToken() {
  const body = {
    username: document.getElementById("token-user").value,
    roles: document.getElementById("token-roles").value,
  };
  const resp = await api("/api/service/token/create", "POST", body);
  if (resp.code === 200) {
    document.getElementById("token-result").innerHTML = `<p><b>Token:</b></p><code style="word-break:break-all;font-size:11px">${resp.data.token}</code>`;
    toast("Token 已生成", "success");
  }
}

async function verifyToken() {
  const token = document.getElementById("token-verify-input").value;
  const resp = await api("/api/service/token/verify", "POST", { token });
  if (resp.code === 200) {
    document.getElementById("token-verify-result").innerHTML = `<p style="color:var(--success)">✓ 有效</p><p>user: ${resp.data.sub}, roles: ${resp.data.roles}</p>`;
  } else {
    document.getElementById("token-verify-result").innerHTML = `<p style="color:var(--danger)">✗ ${resp.message}</p>`;
  }
}

async function registerService() {
  const body = {
    api_id: document.getElementById("svc-id").value,
    name: document.getElementById("svc-name").value,
    endpoint: document.getElementById("svc-endpoint").value,
    owner: document.getElementById("svc-owner").value,
    tags: document.getElementById("svc-tags").value,
  };
  const resp = await api("/api/service/register", "POST", body);
  toast(resp.message, resp.code === 200 ? "success" : "error");
}

async function searchService() {
  const keyword = document.getElementById("svc-search").value;
  const resp = await api(`/api/service/catalog?keyword=${keyword}`);
  if (resp.code === 200) {
    document.getElementById("svc-result").innerHTML = renderList(resp.data, [
      { key: "api_id", label: "ID" },
      { key: "name", label: "名称" },
      { key: "endpoint", label: "端点" },
      { key: "status", label: "状态" },
    ]);
  }
}

// ===========================================================================
// 模块5: 组织团队
// ===========================================================================
async function createTeam() {
  const body = {
    team_id: document.getElementById("team-id").value,
    name: document.getElementById("team-name").value,
    owner: document.getElementById("team-owner").value,
  };
  const resp = await api("/api/org/team/create", "POST", body);
  toast(resp.message, resp.code === 200 ? "success" : "error");
  loadTeams();
}

async function addTeamMember() {
  const body = {
    team_id: document.getElementById("team-add-id").value,
    username: document.getElementById("team-add-user").value,
  };
  const resp = await api("/api/org/team/add_member", "POST", body);
  toast(resp.message, resp.code === 200 ? "success" : "error");
  loadTeams();
}

async function loadTeams() {
  const resp = await api("/api/org/teams");
  if (resp.code === 200 && resp.data.length > 0) {
    document.getElementById("team-list").innerHTML = renderList(resp.data, [
      { key: "team_id", label: "ID" },
      { key: "name", label: "名称" },
      { key: "owner", label: "负责人" },
      { key: "members", label: "成员" },
    ]);
  } else {
    document.getElementById("team-list").innerHTML = '<p class="hint">暂无团队</p>';
  }
}

async function createTask() {
  const body = {
    name: document.getElementById("task-name").value,
    task_type: document.getElementById("task-type").value,
    creator: document.getElementById("task-creator").value,
    assignee: document.getElementById("task-assignee").value,
  };
  const resp = await api("/api/org/task/create", "POST", body);
  if (resp.code === 200) {
    toast(`任务已创建: ${resp.data.task_id}`, "success");
    loadTasks();
  } else {
    toast(resp.message, "error");
  }
}

async function approveTask() {
  const body = {
    task_id: document.getElementById("task-approve-id").value,
    approver: document.getElementById("task-approver").value,
  };
  const resp = await api("/api/org/task/approve", "POST", body);
  toast(resp.message, resp.code === 200 ? "success" : "error");
  loadTasks();
}

async function executeTask() {
  const task_id = document.getElementById("task-approve-id").value;
  const resp = await api("/api/org/task/execute", "POST", { task_id });
  toast(resp.code === 200 ? "执行完成" : resp.message, resp.code === 200 ? "success" : "error");
  loadTasks();
}

async function loadTasks() {
  const resp = await api("/api/org/tasks");
  if (resp.code === 200 && resp.data.length > 0) {
    document.getElementById("task-list").innerHTML = renderList(resp.data, [
      { key: "task_id", label: "ID" },
      { key: "name", label: "名称" },
      { key: "status", label: "状态" },
      { key: "approval_status", label: "审批" },
    ]);
  } else {
    document.getElementById("task-list").innerHTML = '<p class="hint">暂无任务</p>';
  }
}

// ===========================================================================
// 模块6: 性能优化
// ===========================================================================
async function cacheSet() {
  const body = {
    key: document.getElementById("cache-key").value,
    value: document.getElementById("cache-value").value,
  };
  const resp = await api("/api/perf/cache/set", "POST", body);
  toast(resp.message, "success");
  loadCacheStats();
}

async function cacheGet() {
  const body = { key: document.getElementById("cache-key").value };
  const resp = await api("/api/perf/cache/get", "POST", body);
  if (resp.code === 200) {
    const d = resp.data;
    document.getElementById("cache-op-result").innerHTML = d.hit
      ? `<p style="color:var(--success)">✓ 命中: ${d.value}</p>`
      : '<p style="color:var(--danger)">✗ 未命中</p>';
  }
}

async function loadCacheStats() {
  const resp = await api("/api/perf/cache/stats");
  if (resp.code === 200) {
    const d = resp.data;
    document.getElementById("cache-stats").innerHTML = `
      <p>大小: ${d.size} / ${d.max_size}</p>
      <p>命中: ${d.hits}, 未命中: ${d.misses}</p>
      <p>命中率: <b>${(d.hit_rate * 100).toFixed(1)}%</b></p>
    `;
  }
}

async function loadPerfReport() {
  const resp = await api("/api/perf/report");
  if (resp.code === 200) {
    const d = resp.data;
    let html = `<p>慢操作数: ${d.slow_query_count}</p>`;
    const histograms = d.metrics?.histograms || {};
    if (Object.keys(histograms).length > 0) {
      html += '<ul class="info-list">';
      for (const [k, v] of Object.entries(histograms)) {
        html += `<li><b>${k}</b>: count=${v.count}, avg=${v.avg.toFixed(4)}s, p95=${v.p95.toFixed(4)}s</li>`;
      }
      html += '</ul>';
    }
    document.getElementById("perf-report").innerHTML = html;
  }
}

// ===========================================================================
// 初始化
// ===========================================================================
refreshDashboard();

// ===========================================================================
// 模块7: 报表平台
// ===========================================================================

// 切换报表类型表单
function toggleReportForm() {
  const type = document.getElementById("rpt-type").value;
  document.getElementById("rpt-agg-opts").style.display = type === "aggregate" ? "flex" : "none";
}

// 创建报表
async function createReport() {
  const body = {
    name: document.getElementById("rpt-name").value.trim(),
    type: document.getElementById("rpt-type").value,
    description: document.getElementById("rpt-desc").value,
    source_layer: document.getElementById("rpt-layer").value,
    source_table: document.getElementById("rpt-table").value,
    columns: document.getElementById("rpt-columns").value,
    group_by: document.getElementById("rpt-group-by").value,
    agg_col: document.getElementById("rpt-agg-col").value,
    agg_fn: document.getElementById("rpt-agg-fn").value,
  };
  if (!body.name) return toast("请填写报表名称", "error");
  const resp = await api("/api/report/create", "POST", body);
  toast(resp.message, resp.code === 200 ? "success" : "error");
  if (resp.code === 200) {
    document.getElementById("rpt-name").value = "";
    document.getElementById("rpt-desc").value = "";
    loadReports();
  }
}

// 加载报表列表
async function loadReports() {
  const resp = await api("/api/report/list");
  const list = resp.data || [];
  // 更新报表列表
  if (list.length === 0) {
    document.getElementById("report-list").innerHTML = '<p class="hint">暂无报表</p>';
  } else {
    const typeLabels = { table: "表格", summary: "汇总", aggregate: "聚合" };
    let html = '<table><thead><tr><th>ID</th><th>名称</th><th>类型</th><th>状态</th><th>创建时间</th><th>操作</th></tr></thead><tbody>';
    list.forEach(r => {
      const statusIcon = r.status === "generated" ? "✅" : "📝";
      html += `<tr>
        <td style="font-size:11px">${r.report_id}</td>
        <td><b>${r.name}</b></td>
        <td>${typeLabels[r.type] || r.type}</td>
        <td>${statusIcon} ${r.status}</td>
        <td style="font-size:11px">${r.created_at}</td>
        <td>
          <button class="btn btn-sm btn-primary" onclick="generateReport('${r.report_id}')">生成</button>
          <button class="btn btn-sm" onclick="viewReport('${r.report_id}')">查看</button>
          <button class="btn btn-sm" style="color:var(--danger)" onclick="deleteReport('${r.report_id}')">删除</button>
        </td>
      </tr>`;
    });
    html += '</tbody></table>';
    document.getElementById("report-list").innerHTML = html;
  }
  // 更新调度任务中的报表下拉
  const sel = document.getElementById("sch-report-id");
  if (sel) {
    sel.innerHTML = '<option value="">-- 选择报表 --</option>';
    list.forEach(r => { sel.innerHTML += `<option value="${r.report_id}">${r.name}</option>`; });
  }
}

// 生成报表数据
async function generateReport(report_id) {
  toast("正在生成报表...", "info");
  const resp = await api("/api/report/generate", "POST", { report_id });
  if (resp.code === 200) {
    toast(resp.message, "success");
    viewReport(report_id);
    loadReports();
  } else {
    toast(resp.message, "error");
  }
}

// 查看报表
async function viewReport(report_id) {
  const resp = await api("/api/report/list");
  const list = resp.data || [];
  const report = list.find(r => r.report_id === report_id);
  if (!report) return toast("报表不存在", "error");

  const preview = document.getElementById("report-preview");
  if (report.type === "summary" && report.data && report.data.numeric_summary) {
    const ns = report.data.numeric_summary;
    let html = `<p><b>总行数:</b> ${report.data.total_rows}, <b>总列数:</b> ${report.data.total_columns}</p>`;
    html += '<table><thead><tr><th>列名</th><th>计数</th><th>平均值</th><th>最小值</th><th>最大值</th><th>总和</th></tr></thead><tbody>';
    for (const [col, stats] of Object.entries(ns)) {
      html += `<tr><td><b>${col}</b></td><td>${stats.count}</td><td>${stats.mean}</td><td>${stats.min}</td><td>${stats.max}</td><td>${stats.sum}</td></tr>`;
    }
    html += '</tbody></table>';
    preview.innerHTML = html;
  } else if (report.data && report.data.data) {
    renderTable(preview, report.data);
  } else {
    preview.innerHTML = '<p class="hint">报表尚未生成数据，请点击“生成”按钮</p>';
  }
  // 保存当前报表ID用于导出
  window._currentReportId = report_id;
}

// 删除报表
async function deleteReport(report_id) {
  if (!confirm("确认删除此报表?")) return;
  const resp = await api("/api/report/delete", "POST", { report_id });
  toast(resp.message, resp.code === 200 ? "success" : "error");
  loadReports();
}

// 导出报表
function exportReport(fmt) {
  const rid = window._currentReportId;
  if (!rid) return toast("请先查看一个报表", "error");
  const a = document.createElement("a");
  fetch("/api/report/export", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ report_id: rid, format: fmt }),
  }).then(r => r.blob()).then(blob => {
    const url = URL.createObjectURL(blob);
    a.href = url;
    a.download = `report.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  });
}

// ===========================================================================
// 模块8: 调度任务
// ===========================================================================

// 切换调度任务类型表单
function toggleScheduleForm() {
  const type = document.getElementById("sch-type").value;
  document.querySelectorAll(".sch-form").forEach(f => f.style.display = "none");
  const form = document.getElementById("sch-form-" + type);
  if (form) form.style.display = "block";
}

// 刷新调度任务中的数据源下拉
async function refreshScheduleDsOptions() {
  const resp = await api("/api/datasource/list");
  const list = resp.data || [];
  const sel = document.getElementById("sch-ds-name");
  if (sel) {
    sel.innerHTML = '<option value="">-- 选择数据源 --</option>';
    list.forEach(ds => { sel.innerHTML += `<option value="${ds.name}">${ds.name}</option>`; });
  }
  // 刷新报表下拉
  loadReports();
}

// 创建调度任务
async function createSchedule() {
  const name = document.getElementById("sch-name").value.trim();
  if (!name) return toast("请填写任务名称", "error");
  const task_type = document.getElementById("sch-type").value;
  const body = {
    name,
    task_type,
    interval_sec: document.getElementById("sch-interval").value,
    description: document.getElementById("sch-desc").value,
  };

  if (task_type === "etl") {
    body.source_layer = document.getElementById("sch-src-layer").value;
    body.source_table = document.getElementById("sch-src-table").value;
    body.target_layer = document.getElementById("sch-tgt-layer").value;
    body.target_table = document.getElementById("sch-tgt-table").value;
    const steps = [];
    if (document.getElementById("sch-etl-dedup").checked) steps.push({ type: "dedup", params: {} });
    if (document.getElementById("sch-etl-filter-null").checked) steps.push({ type: "filter_null", params: { columns: [] } });
    body.etl_steps = steps;
  } else if (task_type === "data_sync") {
    body.datasource_name = document.getElementById("sch-ds-name").value;
    body.query = document.getElementById("sch-sync-query").value;
    body.target_layer = document.getElementById("sch-sync-layer").value;
    body.target_table = document.getElementById("sch-sync-table").value;
  } else if (task_type === "report_gen") {
    body.report_id = document.getElementById("sch-report-id").value;
  } else if (task_type === "warehouse_promote") {
    body.source_layer = document.getElementById("sch-promote-src-layer").value;
    body.source_table = document.getElementById("sch-promote-table").value;
  }

  const resp = await api("/api/schedule/create", "POST", body);
  toast(resp.message, resp.code === 200 ? "success" : "error");
  if (resp.code === 200) {
    document.getElementById("sch-name").value = "";
    document.getElementById("sch-desc").value = "";
    loadSchedules();
  }
}

// 加载调度任务列表
async function loadSchedules() {
  const resp = await api("/api/schedule/list");
  const list = resp.data || [];
  if (list.length === 0) {
    document.getElementById("schedule-list").innerHTML = '<p class="hint">暂无调度任务</p>';
    return;
  }
  const typeLabels = { etl: "ETL加工", data_sync: "数据同步", report_gen: "报表生成", warehouse_promote: "层间流转" };
  const statusLabels = { stopped: "⚪ 已停止", running: "🟢 运行中", paused: "🟡 已暂停" };
  let html = '<table><thead><tr><th>ID</th><th>名称</th><th>类型</th><th>状态</th><th>间隔</th><th>上次执行</th><th>操作</th></tr></thead><tbody>';
  list.forEach(s => {
    const statusLabel = statusLabels[s.status] || s.status;
    html += `<tr>
      <td style="font-size:11px">${s.schedule_id}</td>
      <td><b>${s.name}</b></td>
      <td>${typeLabels[s.task_type] || s.task_type}</td>
      <td>${statusLabel}</td>
      <td>${s.interval_sec}s</td>
      <td style="font-size:11px">${s.last_run || "-"}</td>
      <td>
        ${s.status !== "running" ? `<button class="btn btn-sm btn-primary" onclick="startSchedule('${s.schedule_id}')">启动</button>` : `<button class="btn btn-sm" style="color:var(--warning)" onclick="stopSchedule('${s.schedule_id}')">停止</button>`}
        <button class="btn btn-sm" onclick="runScheduleNow('${s.schedule_id}')">立即执行</button>
        <button class="btn btn-sm" onclick="viewScheduleLogs('${s.schedule_id}')">日志</button>
        <button class="btn btn-sm" style="color:var(--danger)" onclick="deleteSchedule('${s.schedule_id}')">删除</button>
      </td>
    </tr>`;
  });
  html += '</tbody></table>';
  document.getElementById("schedule-list").innerHTML = html;
}

// 启动调度
async function startSchedule(schedule_id) {
  const resp = await api("/api/schedule/start", "POST", { schedule_id });
  toast(resp.message, resp.code === 200 ? "success" : "error");
  setTimeout(loadSchedules, 500);
}

// 停止调度
async function stopSchedule(schedule_id) {
  const resp = await api("/api/schedule/stop", "POST", { schedule_id });
  toast(resp.message, resp.code === 200 ? "success" : "error");
  setTimeout(loadSchedules, 500);
}

// 立即执行
async function runScheduleNow(schedule_id) {
  toast("正在执行...", "info");
  const resp = await api("/api/schedule/run_now", "POST", { schedule_id });
  if (resp.code === 200) {
    toast(resp.message, "success");
    loadSchedules();
    viewScheduleLogs(schedule_id);
  } else {
    toast(resp.message, "error");
  }
}

// 查看日志
async function viewScheduleLogs(schedule_id) {
  const resp = await api("/api/schedule/logs", "POST", { schedule_id });
  if (resp.code === 200 && resp.data.length > 0) {
    let html = '<table><thead><tr><th>时间</th><th>状态</th><th>详情</th></tr></thead><tbody>';
    resp.data.forEach(log => {
      const statusColor = log.status === "success" ? "var(--success)" : log.status === "error" ? "var(--danger)" : "var(--text)";
      html += `<tr><td style="font-size:11px">${log.time}</td><td style="color:${statusColor}"><b>${log.status}</b></td><td>${log.detail}</td></tr>`;
    });
    html += '</tbody></table>';
    document.getElementById("schedule-logs").innerHTML = html;
  } else {
    document.getElementById("schedule-logs").innerHTML = '<p class="hint">暂无执行日志</p>';
  }
}

// 删除调度任务
async function deleteSchedule(schedule_id) {
  if (!confirm("确认删除此调度任务?")) return;
  const resp = await api("/api/schedule/delete", "POST", { schedule_id });
  toast(resp.message, resp.code === 200 ? "success" : "error");
  loadSchedules();
}
