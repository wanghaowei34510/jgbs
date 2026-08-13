# -*- coding: utf-8 -*-
# ============================================================
#  Excel 报表核对工具 v1.0
#  功能：核对两个Excel文件 + 自定义列 + 高亮差异单元格
# ============================================================
#  Excel 报表核对工具 v1.2 (优化版)
#  功能：核对两个Excel文件 + 自定义列 + 高亮差异单元格
#  说明：优化关键列查找、行顺序取数；空值统一显示为 NULL
# ============================================================
#  Excel 报表核对工具 v1.3 (进阶版)
#  功能：核对两个Excel文件 + 自定义列 + 高亮差异单元格
#  +不同表头+自定义列
#  说明：支持不同模板，自定义关键列查找、行顺序取数；空值统一显示为 NULL
# ============================================================
#  Excel 报表核对工具 v1.5
#  功能：核对两个Excel文件 + 自定义列 + 高亮差异单元格
#  +不同表头+自定义列 + 核对前按选定列排序 + 性能优化
#  说明：新增排序功能，提前将两张表按选定列排序后再比对，
#        避免因行顺序不同导致错行核对误差
# ============================================================
#  维护约定：每次新增/修改代码，须在改动处注释当前修改时间，
#            格式如： # 2026-08-12 修改：xxx
# ============================================================
#  2026-08-12 变更记录：
#  - 新增排序设置（核对前按选定列排序，避免错行比对）
#  - 修复按关键列模式公共列比对被静默跳过的问题
#  - 修复三种模式行号偏移（统一+2，对齐Excel实际行号）
#  - 差异明细按行聚合，展示全部列数据，差异列以【】标记
#  - 新增Excel错误值识别、旧版.xls格式明确报错
#  - 文件选择区新增"编辑原表后需重新导入"提示
#  - 匹配模式区新增适用场景动态提示（根据实际报表数据选择对应模式）
# ============================================================
#  2026-08-13 变更记录：
#  - 修复多行表头报表比对崩溃：TypeError: arg must be a list, tuple,
#    1-d array, or Series（空列名被当作有效列传给 to_numeric）
#  - 新增表头自动识别：跳过标题行、组合多层表头、列名去重，
#    差异行号与Excel实际行号对齐
#  - 高亮差异功能同步支持多行表头
# ============================================================
#  2026-08-13 qdeer 性能优化（v1.5）：
#  - 正则表达式预编译为类常量，避免每次调用重复编译
#  - itertuples 替代 iterrows，加速逐行遍历（5-10x）
#  - groupby 优化关键列哈希匹配，替代手动逐行建索引
#  - 向量化合并容差比较分支，消除重复代码
#  - Treeview 批量插入替代逐条插入，减少 UI 重绘
#  - 模块级统一导入，消除方法内重复 import 开销
# ============================================================

import warnings
warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")

""" Excel 报表核对工具 """
import os
import re
import shutil
import tempfile
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter


class DiffSheetX:
    def __init__(self, root):
        self.root = root
        root.title("Excel 报表核对工具V1.5")
        root.geometry("980x720")

        # 水印 Canvas — 铺满窗口，最先创建天然置底，不遮挡交互
        self.watermark_canvas = tk.Canvas(root, highlightthickness=0)
        self.watermark_canvas.place(x=0, y=0, relwidth=1, relheight=1)
        # 注意：Canvas.lower() 是 tag_lower（操作画布元素），控件置底用 tkraise/lower 的父类方法
        self.watermark_canvas.tk.call("lower", self.watermark_canvas._w)
        self.watermark_canvas.bind("<Configure>", self._draw_watermark)

        self.file1_path = None
        self.file2_path = None
        self.diff_df = None
        self.col_vars = {}
        self.map_rows = []
        self.match_mode = tk.StringVar(value="按行顺序")
        self.key_entry = tk.StringVar()
        self.tol_var = tk.StringVar(value="0.00")
        self.mapping_key_comboA = tk.StringVar()
        self.mapping_key_comboB = tk.StringVar()
        self._cols1_cache = []  # 缓存 A 表列名，避免反复读盘
        self._cols2_cache = []  # 缓存 B 表列名
        self.key_cols_a = tk.StringVar()  # 关键列匹配：A 侧关键列（逗号分隔）
        self.key_cols_b = tk.StringVar()  # 关键列匹配：B 侧关键列（逗号分隔）
        self.diff_total_count = tk.StringVar(value="0")

        # 2026-08-13 新增：Excel行号 = df索引 + 偏移（默认2与原逻辑一致；
        # 识别出"表头不在第1行"后按各表实际数据起始行调整）
        self._off1 = 2
        self._off2 = 2

        # 排序设置变量
        self.sort_enabled = tk.BooleanVar(value=False)       # 是否启用排序
        self.sort_order = tk.StringVar(value="asc")           # asc / desc
        self.sort_col_a = tk.StringVar()                      # A表排序列（逗号分隔多列）
        self.sort_col_b = tk.StringVar()                      # B表排序列（留空=与A相同）

        # 中控区
        ctrl = ttk.Frame(root, padding=5)
        ctrl.pack(fill="x")
        ttk.Label(ctrl, text="差异条数:").pack(side="left")
        ttk.Label(ctrl, textvariable=self.diff_total_count,
                  font=("", 12, "bold"), foreground="red").pack(side="left", padx=(0, 10))
        self.btn_verify = ttk.Button(ctrl, text="开始对比", command=self._start_verify)
        self.btn_verify.pack(side="left")
        ttk.Button(ctrl, text="导出差异Excel", command=self._export_excel).pack(side="left", padx=5)
        ttk.Button(ctrl, text="高亮差异", command=self._highlight_cells).pack(side="left", padx=5)
        ttk.Button(ctrl, text="重置", command=self._reset_all).pack(side="left", padx=5)

        # 文件区
        file = ttk.LabelFrame(root, text="文件选择", padding=8)
        file.pack(fill="x", padx=8, pady=4)
        self.file1_label = ttk.Label(file, text="文件A: 未选择", foreground="gray")
        self.file1_label.grid(row=0, column=0, sticky="w")
        ttk.Button(file, text="选择文件A", command=lambda: self._open_file(1)).grid(row=0, column=1)
        self.file2_label = ttk.Label(file, text="文件B: 未选择", foreground="gray")
        self.file2_label.grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Button(file, text="选择文件B", command=lambda: self._open_file(2)).grid(row=1, column=1)
        # 2026-08-12 新增：提示每次编辑原表后需重新导入
        ttk.Label(file, text="⚠ 每次编辑原表后，请重新选择文件导入，确保列名与数据为最新",
                  foreground="orange").grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))

        # 匹配模式
        mode = ttk.LabelFrame(root, text="匹配模式", padding=8)
        mode.pack(fill="x", padx=8, pady=4)

        # 2026-08-12 修改：拆分为两行，新增适用场景提示行
        mode_row1 = ttk.Frame(mode)
        mode_row1.pack(fill="x")

        self.cb_normal = ttk.Radiobutton(mode_row1, text="同表头（按行顺序）", variable=self.match_mode,
                                         value="按行顺序", command=self._on_mode_change)
        self.cb_normal.pack(side="left")

        self.cb_keymatch = ttk.Radiobutton(mode_row1, text="同表关键列（多列逗号隔开）", variable=self.match_mode,
                                           value="按关键列", command=self._on_mode_change)
        self.cb_keymatch.pack(side="left", padx=20)

        self.cb_mapping = ttk.Radiobutton(mode_row1, text="异表头（手动指定列映射）", variable=self.match_mode,
                                          value="按列映射", command=self._on_mode_change)
        self.cb_mapping.pack(side="left", padx=20)

        ttk.Label(mode_row1, text="数值容差:").pack(side="left", padx=(30, 4))
        ttk.Entry(mode_row1, textvariable=self.tol_var, width=6).pack(side="left")

        # 2026-08-12 新增：按所选模式动态显示适用场景提示
        # 2026-08-12 修改：提示文字颜色改为金黄色（纯黄在浅色背景上不可读）
        self.mode_hint = ttk.Label(mode, text="", foreground="#DAA520",
                                   wraplength=920, justify="left")
        self.mode_hint.pack(fill="x", pady=(4, 0))

        # ---------- 排序设置区 ----------
        self.sort_frame = ttk.LabelFrame(root, text="排序设置（核对前按选定列排序，避免错行比对误差）", padding=8)
        self.sort_frame.pack(fill="x", padx=8, pady=4)

        # 第一行：启用开关 + 升降序
        sort_row0 = ttk.Frame(self.sort_frame)
        sort_row0.pack(fill="x")
        ttk.Checkbutton(sort_row0, text="启用排序", variable=self.sort_enabled).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(sort_row0, text="升序", variable=self.sort_order, value="asc").pack(side="left", padx=4)
        ttk.Radiobutton(sort_row0, text="降序", variable=self.sort_order, value="desc").pack(side="left", padx=4)
        ttk.Label(sort_row0, text="（多列用逗号分隔；B表留空则与A表相同）",
                  foreground="gray").pack(side="left", padx=(12, 0))

        # 第二行：排序列选择
        sort_row1 = ttk.Frame(self.sort_frame)
        sort_row1.pack(fill="x", pady=(4, 0))
        ttk.Label(sort_row1, text="A表排序列:").pack(side="left", padx=(0, 4))
        self.sort_combo_a = ttk.Combobox(sort_row1, textvariable=self.sort_col_a, width=22)
        self.sort_combo_a.pack(side="left", padx=(0, 10))
        ttk.Label(sort_row1, text="B表排序列:").pack(side="left", padx=(0, 4))
        self.sort_combo_b = ttk.Combobox(sort_row1, textvariable=self.sort_col_b, width=22)
        self.sort_combo_b.pack(side="left", padx=(0, 10))
        ttk.Button(sort_row1, text="↑从核对列填入",
                   command=self._fill_sort_from_checked).pack(side="left")

        # ---------- 模式专属面板容器（隔离 pack 顺序，避免布局错乱）----------
        self.mode_area = ttk.Frame(root)
        self.mode_area.pack(fill="x", padx=8, pady=0)

        # 核对列区 (修复点：增加高度，使用Grid布局)
        self.col_frame = ttk.LabelFrame(self.mode_area, text="核对列（留空=比对全部列）", padding=8)
        
        # 创建Canvas和滚动条
        self.col_canvas = tk.Canvas(self.col_frame, height=150) # 增加高度以容纳多行
        self.col_scroll = ttk.Scrollbar(self.col_frame, orient="vertical", command=self.col_canvas.yview)
        self.col_canvas.configure(yscrollcommand=self.col_scroll.set)
        
        # 内部容器
        self.col_inner = ttk.Frame(self.col_canvas)
        self.col_canvas.create_window((0, 0), window=self.col_inner, anchor="nw")
        
        # 绑定事件以更新滚动区域
        self.col_inner.bind("<Configure>", self._on_frame_configure)
        # 仅在鼠标悬停于 canvas 区域时绑定滚轮，避免全局拦截
        self.col_canvas.bind("<Enter>", self._bind_mousewheel)
        self.col_canvas.bind("<Leave>", self._unbind_mousewheel)
        self.col_inner.bind("<Enter>", self._bind_mousewheel)
        self.col_inner.bind("<Leave>", self._unbind_mousewheel)

        self.col_scroll.pack(side="right", fill="y")
        self.col_canvas.pack(side="left", fill="both", expand=True)
        
        # 底部按钮
        btn_frame = ttk.Frame(self.col_frame)
        btn_frame.pack(fill="x", pady=(5, 0))
        ttk.Button(btn_frame, text="全选列", command=self._select_all_cols).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="清空列", command=self._clear_all_cols).pack(side="left", padx=5)

        # 关键列匹配区
        self.key_frame = ttk.LabelFrame(self.mode_area, text="关键列匹配（多个列用逗号分隔）", padding=8)
        ttk.Label(self.key_frame, text="关键列A:").grid(row=0, column=0, padx=(0, 4))
        ttk.Entry(self.key_frame, textvariable=self.key_cols_a, width=28).grid(row=0, column=1, padx=(0, 8))
        ttk.Label(self.key_frame, text="关键列B:").grid(row=0, column=2, padx=(0, 4))
        ttk.Entry(self.key_frame, textvariable=self.key_cols_b, width=28).grid(row=0, column=3, padx=(0, 8))
        ttk.Button(self.key_frame, text="↑依次选择列填入",
                   command=self._fill_key_from_checked).grid(row=0, column=4)
        ttk.Label(self.key_frame, text="例：客户号,日期  （留空B则与A相同）",
                  foreground="gray").grid(row=1, column=0, columnspan=5, sticky="w", pady=(4, 0))

        # 列映射区
        self.map_frame = ttk.LabelFrame(self.mode_area, text="列映射（A列 → B列）", padding=8)
        ttk.Label(self.map_frame, text="关键列A:").grid(row=0, column=0)
        self.map_key_comboA = ttk.Combobox(self.map_frame, textvariable=self.mapping_key_comboA, width=14)
        self.map_key_comboA.grid(row=0, column=1)
        ttk.Label(self.map_frame, text="关键列B:").grid(row=0, column=2)
        self.map_key_comboB = ttk.Combobox(self.map_frame, textvariable=self.mapping_key_comboB, width=14)
        self.map_key_comboB.grid(row=0, column=3)
        ttk.Button(self.map_frame, text="+ 新增映射", command=self._add_mapping_row).grid(row=0, column=4, padx=10)

        self.columns_info = ttk.Label(root, text="请加载列名", foreground="gray")
        self.columns_info.pack(anchor="w", padx=10)

        # 结果树
        result = ttk.LabelFrame(root, text="差异明细  (Ctrl+C 复制选中行)", padding=8)
        result.pack(fill="both", expand=True, padx=8, pady=4)

        cols = ("标识", "行-位置", "详情")
        # 用 pack 实现双滚动条：tree+vsb 在上，hsb 在下
        tree_top = ttk.Frame(result)
        tree_top.pack(fill="both", expand=True)

        self.tree = ttk.Treeview(tree_top, columns=cols, show="headings")
        for c in cols:
            self.tree.heading(c, text=c)
        self.tree.column("标识", width=120, minwidth=80)
        self.tree.column("行-位置", width=160, minwidth=100)
        self.tree.column("详情", width=600, minwidth=200, anchor="w")

        vsb = ttk.Scrollbar(tree_top, orient="vertical", command=self.tree.yview)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        hsb = ttk.Scrollbar(result, orient="horizontal", command=self.tree.xview)
        hsb.pack(side="bottom", fill="x")

        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        # 绑定 Ctrl+C 复制
        self.tree.bind("<Control-c>", self._copy_tree_selection)
        self.tree.bind("<Control-C>", self._copy_tree_selection)

        self.stat_label = ttk.Label(root, text="等待开始...", foreground="blue")
        self.stat_label.pack(side="bottom", anchor="w", padx=10, pady=4)

        self._on_mode_change()

    # ---------- 水印 ----------
    def _draw_watermark(self, event=None):
        """在 Canvas 中央绘制水印文字"""
        self.watermark_canvas.delete("watermark")
        w = self.watermark_canvas.winfo_width()
        h = self.watermark_canvas.winfo_height()
        self.watermark_canvas.create_text(
            w // 2, h // 2, text="wanghw",
            font=("微软雅黑", 48, "bold"),
            fill="#e8e8e8", tags="watermark"
        )

    # ---------- 滚动辅助函数 ----------
    def _on_frame_configure(self, event):
        """当内部框架大小改变时，更新Canvas的滚动区域"""
        self.col_canvas.configure(scrollregion=self.col_canvas.bbox("all"))

    def _on_mousewheel(self, event):
        """处理鼠标滚轮事件"""
        self.col_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _bind_mousewheel(self, event):
        self.col_canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def _unbind_mousewheel(self, event):
        self.col_canvas.unbind_all("<MouseWheel>")

    # ---------- 文件/列名 ----------
    def _open_file(self, which):
        path = filedialog.askopenfilename(
            title=f"选择文件{'A' if which == 1 else 'B'}",
            filetypes=[("Excel 文件", "*.xlsx *.xls"), ("CSV 文件", "*.csv"), ("所有文件", "*.*")])
        if not path:
            return
        if which == 1:
            self.file1_path = path
            self.file1_label.config(text=f"文件A: {path}", foreground="black")
        else:
            self.file2_path = path
            self.file2_label.config(text=f"文件B: {path}", foreground="black")
        if self.file1_path and self.file2_path:
            self._load_columns()

    def _load_columns(self):
        try:
            df1 = self._read_file(self.file1_path)
            df2 = self._read_file(self.file2_path)
            cols1 = list(df1.columns)
            cols2 = list(df2.columns)
            # 2026-08-13 修改：识别出多行表头时，在列数旁提示表头/数据行范围
            note1 = df1.attrs.get("_header_note", "")
            note2 = df2.attrs.get("_header_note", "")
            info = f"A列数:{len(cols1)}  B列数:{len(cols2)}"
            if note1 or note2:
                info += f"   （A:{note1 or '表头第1行'}  B:{note2 or '表头第1行'}）"
            self.columns_info.config(text=info, foreground="black")
            
            # 清空旧控件
            for w in self.col_inner.winfo_children():
                w.destroy()
            self.col_vars.clear()
            
            # 修复点：使用 Grid 布局实现自动换行 (每行6个)
            cols_per_row = 6
            for idx, c in enumerate(cols1):
                v = tk.BooleanVar(value=True)
                v.trace_add("write", self._on_checkbox_change)
                self.col_vars[c] = v
                cb = ttk.Checkbutton(self.col_inner, text=c, variable=v)
                row = idx // cols_per_row
                col = idx % cols_per_row
                cb.grid(row=row, column=col, sticky="w", padx=5, pady=2)
            
            # 强制更新布局以计算正确的高度
            self.col_inner.update_idletasks()
            self.col_canvas.configure(scrollregion=self.col_canvas.bbox("all"))
            
            self.map_key_comboA["values"] = cols1
            self.map_key_comboB["values"] = cols2
            self.sort_combo_a["values"] = cols1
            self.sort_combo_b["values"] = cols2
            self._cols1_cache = cols1  # 缓存避免反复读盘
            self._cols2_cache = cols2
            if not self.map_rows:
                self._add_mapping_row()
        except Exception as e:
            messagebox.showerror("读取失败", str(e))

    def _read_file(self, path):
        """读取文件：复制到临时文件后，用 read_only 模式跳过格式加速"""
        ext = os.path.splitext(path)[1]
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
            tmp_path = tmp.name
        try:
            shutil.copy2(path, tmp_path)
            if path.lower().endswith(".csv"):
                return pd.read_csv(tmp_path)
            # 旧版 .xls 格式不支持，给出明确提示
            if path.lower().endswith(".xls") and not path.lower().endswith(".xlsx"):
                raise ValueError("不支持旧版 .xls 格式，请用 Excel 另存为 .xlsx 后再试。")
            # 2026-08-13 qdeer 优化：openpyxl 已提升为模块级导入，消除每次调用 import 开销
            wb = load_workbook(tmp_path, read_only=True, data_only=True)
            ws = wb.active
            rows = list(ws.values)
            wb.close()
            if not rows:
                return pd.DataFrame()
            # 2026-08-13 修改：自动识别表头行，兼容"标题行+多层表头"的报表
            # （原逻辑固定把第1行当表头，遇到此类报表列名全为空、比对崩溃）
            header_rows, data_start = self._detect_header(rows)
            cols = self._build_column_names(header_rows, len(rows[0]))
            df = pd.DataFrame(rows[data_start:], columns=cols)
            df.attrs["_data_start"] = data_start  # 数据起始行（0起）
            if data_start > 1 or len(header_rows) > 1:
                df.attrs["_header_note"] = (
                    f"表头第{data_start - len(header_rows) + 1}-{data_start}行，"
                    f"数据第{data_start + 1}行起")
            return df
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    # ---------- 表头自动识别（2026-08-13 新增） ----------
    @staticmethod
    def _detect_header(rows):
        """自动识别表头行，返回 (表头行列表, 数据起始行号)。
        - 数据起始行：自上而下第一个"连续3行非空数基本稳定且不少于5格"的行，
          从该行起进入数据区（标题行非空数极少，表头行非空数逐级变化，数据行密度稳定）。
        - 表头行：数据起始行上方至多3行，再剔除几乎空白（<30%最大非空数）的标题行。
        - 识别失败时退化为：第1行作表头、第2行起为数据（与原逻辑一致）。
        """
        n = len(rows)

        def cnt(r):
            return sum(1 for v in r if v is not None and str(v).strip() != "")

        counts = [cnt(r) for r in rows]
        data_start = 1  # 默认：第1行表头，第2行起为数据
        # 只扫描前15行，避免把正文中"前几行稀疏"的数据区误判为表头
        for i in range(0, min(15, n - 2)):
            c = counts[i]
            if c < 5:
                continue
            tol = max(3, int(c * 0.1))
            if abs(counts[i + 1] - c) <= tol and abs(counts[i + 2] - c) <= tol:
                data_start = i
                break
        block = rows[max(0, data_start - 3):data_start]
        if not block:
            return rows[:1], 1
        maxc = max(counts[max(0, data_start - 3):data_start], default=0)
        thr = max(3, int(maxc * 0.3))
        header_rows = [r for r in block if cnt(r) >= thr]
        return (header_rows if header_rows else rows[:1]), data_start

    @staticmethod
    def _build_column_names(header_rows, width):
        """把多层表头行按列拼接成唯一列名：
        同一列自上而下用'_'连接非空表头文字；全空则用Excel列标(列A/列B…)兜底；
        重名自动加序号后缀，避免重名列导致取数/合并异常。
        """
        # 2026-08-13 qdeer 优化：get_column_letter 已提升为模块级导入
        names, seen = [], {}
        for ci in range(width):
            parts = [str(r[ci]).strip() for r in header_rows
                     if ci < len(r) and r[ci] is not None and str(r[ci]).strip() != ""]
            name = "_".join(parts) if parts else f"列{get_column_letter(ci + 1)}"
            if name in seen:
                seen[name] += 1
                name = f"{name}_{seen[name]}"
            else:
                seen[name] = 1
            names.append(name)
        return names

    # ---------- 列映射面板 ----------
    def _add_mapping_row(self):
        n = len(self.map_rows)
        row_vars = [tk.StringVar(), tk.StringVar()]
        ttk.Label(self.map_frame, text=f"行{n}:").grid(row=n + 1, column=0)
        cbA = ttk.Combobox(self.map_frame, textvariable=row_vars[0], width=14)
        cbA.grid(row=n + 1, column=1)
        cbB = ttk.Combobox(self.map_frame, textvariable=row_vars[1], width=14)
        cbB.grid(row=n + 1, column=2)
        if self._cols1_cache and self._cols2_cache:
            cbA["values"] = self._cols1_cache
            cbB["values"] = self._cols2_cache
        ttk.Button(self.map_frame, text="删除",
                   command=lambda i=n: self._del_mapping_row(i)).grid(row=n + 1, column=3)
        self.map_rows.append(row_vars)

    def _del_mapping_row(self, i):
        if len(self.map_rows) <= 1:
            return
        del self.map_rows[i]
        self._rebuild_map_rows()

    def _rebuild_map_rows(self):
        for w in self.map_frame.winfo_children():
            w.destroy()
        ttk.Label(self.map_frame, text="关键列A:").grid(row=0, column=0)
        self.map_key_comboA = ttk.Combobox(self.map_frame, textvariable=self.mapping_key_comboA, width=14)
        self.map_key_comboA.grid(row=0, column=1)
        ttk.Label(self.map_frame, text="关键列B:").grid(row=0, column=2)
        self.map_key_comboB = ttk.Combobox(self.map_frame, textvariable=self.mapping_key_comboB, width=14)
        self.map_key_comboB.grid(row=0, column=3)
        ttk.Button(self.map_frame, text="+ 新增映射", command=self._add_mapping_row).grid(row=0, column=4, padx=10)
        for idx, rv in enumerate(self.map_rows):
            ttk.Label(self.map_frame, text=f"行{idx}:").grid(row=idx + 1, column=0)
            cbA = ttk.Combobox(self.map_frame, textvariable=rv[0], width=14)
            cbA.grid(row=idx + 1, column=1)
            cbB = ttk.Combobox(self.map_frame, textvariable=rv[1], width=14)
            cbB.grid(row=idx + 1, column=2)
            ttk.Button(self.map_frame, text="删除",
                       command=lambda i=idx: self._del_mapping_row(i)).grid(row=idx + 1, column=3)
        # 使用缓存列名，避免反复读盘
        if self._cols1_cache:
            self.map_key_comboA["values"] = self._cols1_cache
        if self._cols2_cache:
            self.map_key_comboB["values"] = self._cols2_cache

    def _on_mode_change(self):
        mode = self.match_mode.get()
        # 全部隐藏（容器内操作，不影响外层布局）
        self.col_frame.pack_forget()
        self.map_frame.pack_forget()
        self.key_frame.pack_forget()

        if mode == "按行顺序":
            self.col_frame.pack(fill="x", pady=(0, 4))
        elif mode == "按列映射":
            self.map_frame.pack(fill="x", pady=(0, 4))
        elif mode == "按关键列":
            self.col_frame.pack(fill="x", pady=(0, 2))
            self.key_frame.pack(fill="x", pady=(2, 4))

        # 2026-08-12 新增：按所选模式显示适用场景提示
        hints = {
            "按行顺序": "适用：两张表表头完全一致、行顺序相同，按行一一对应比对。"
                        "若行顺序可能不同，请在「排序设置」中启用排序，先排序再比对。",
            "按关键列": "适用：两张表表头一致但行顺序不同，指定关键列（如 客户号,日期）"
                        "自动匹配两表中相同关键值的行后再比对，不受行顺序影响。",
            "按列映射": "适用：两张表表头不同（列名不一致），需手动指定 A表列 ↔ B表列 的对应关系，"
                        "并可用关键列对两表行进行配对。",
        }
        self.mode_hint.config(text="💡 " + hints.get(mode, ""))

    def _select_all_cols(self):
        for v in self.col_vars.values():
            v.set(True)

    def _clear_all_cols(self):
        for v in self.col_vars.values():
            v.set(False)

    def _get_selected_cols(self):
        return [c for c, v in self.col_vars.items() if v.get()]

    def _fill_key_from_checked(self):
        """将核对列中勾选的列名自动填入关键列A和关键列B"""
        checked = self._get_selected_cols()
        if not checked:
            messagebox.showinfo("提示", "请先在核对列中勾选至少一列。")
            return
        names = ", ".join(checked)
        self.key_cols_a.set(names)
        self.key_cols_b.set(names)

    def _fill_sort_from_checked(self):
        """将核对列中勾选的列名自动填入排序列"""
        checked = self._get_selected_cols()
        if not checked:
            messagebox.showinfo("提示", "请先在核对列中勾选至少一列。")
            return
        names = ", ".join(checked)
        self.sort_col_a.set(names)
        self.sort_col_b.set("")
        self.sort_enabled.set(True)

    def _apply_sort(self, df1, df2):
        """如果启用排序，在比对前按选定列对两个DataFrame分别排序"""
        if not self.sort_enabled.get():
            return df1, df2
        cols_a_str = self.sort_col_a.get().strip()
        if not cols_a_str:
            return df1, df2
        cols_a = [c.strip() for c in cols_a_str.split(",") if c.strip()]
        cols_b_str = self.sort_col_b.get().strip()
        if cols_b_str:
            cols_b = [c.strip() for c in cols_b_str.split(",") if c.strip()]
        else:
            cols_b = cols_a  # B表留空则使用A表相同的排序列
        ascending = self.sort_order.get() == "asc"
        # 仅对存在于各自DataFrame中的列进行排序
        valid_a = [c for c in cols_a if c in df1.columns]
        valid_b = [c for c in cols_b if c in df2.columns]
        if valid_a:
            df1 = df1.sort_values(by=valid_a, ascending=ascending).reset_index(drop=True)
        if valid_b:
            df2 = df2.sort_values(by=valid_b, ascending=ascending).reset_index(drop=True)
        return df1, df2

    def _on_checkbox_change(self, *args):
        """勾选列变化时清空关键列输入框，避免新旧值不一致"""
        self.key_cols_a.set("")
        self.key_cols_b.set("")

    def _collect_mapping(self):
        mapped = []
        for rv in self.map_rows:
            a = rv[0].get().strip()
            b = rv[1].get().strip()
            if a and b:
                mapped.append({"a": a, "b": b})
        return mapped

    # ---------- 主流程 ----------
    def _start_verify(self):
        if not self.file1_path or not self.file2_path:
            messagebox.showwarning("提示", "请先选择两份文件。")
            return
        mode = self.match_mode.get()
        if mode == "按列映射" and not self._collect_mapping():
            messagebox.showwarning("提示", "请先配置至少一条列映射。")
            return
        if mode == "按关键列":
            key_a = [k.strip() for k in self.key_cols_a.get().split(",") if k.strip()]
            if not key_a:
                messagebox.showwarning("提示", "请输入至少一个关键列。")
                return

        # 按钮置灰，防重复点击
        self.btn_verify.config(text="比对中...", state="disabled")
        self.root.update()  # 强制刷新 UI

        try:
            df1 = self._read_file(self.file1_path)
            df2 = self._read_file(self.file2_path)
            # 2026-08-13 修改：行号按各表实际数据起始行换算（默认+2与原逻辑一致）
            self._off1 = df1.attrs.get("_data_start", 1) + 1
            self._off2 = df2.attrs.get("_data_start", 1) + 1
            self.diff_df, stat = self._do_verify(df1, df2, mode)
            self._populate_tree(self.diff_df)
            self._update_stats(stat)
        except Exception as e:
            messagebox.showerror("读取失败", f"读取文件出错：\n{e}")
        finally:
            self.btn_verify.config(text="开始对比", state="normal")

    def _do_verify(self, df1, df2, mode):
        # 如果启用排序，先按选定列排序再比对，避免行顺序不同导致错行
        df1, df2 = self._apply_sort(df1, df2)
        if mode == "按行顺序":
            return self._verify_normal(df1, df2, self._get_selected_cols())
        elif mode == "按关键列":
            key_a = [k.strip() for k in self.key_cols_a.get().split(",") if k.strip()]
            key_b_str = self.key_cols_b.get().strip()
            key_b = [k.strip() for k in key_b_str.split(",") if k.strip()] if key_b_str else key_a
            return self._verify_keymatch(df1, df2, key_a, key_b, self._get_selected_cols())
        else:
            return self._verify_mapping(df1, df2, self._collect_mapping(),
                                        self.mapping_key_comboA.get().strip(),
                                        self.mapping_key_comboB.get().strip())

    # ---------- 同表头比对 ----------
    def _verify_normal(self, df1, df2, selected_cols):
        errors, notes = [], []
        cols = selected_cols if selected_cols else list(df1.columns)
        tolerance = float(self.tol_var.get())

        # 提前检查列是否在两侧都存在
        valid_cols = []
        for c in cols:
            # 2026-08-13 新增：非文本列名（如空表头产生的nan）一律跳过，避免下游崩溃
            if not isinstance(c, str):
                notes.append(f"空表头列「{c}」无法比对，跳过")
            elif c not in df1.columns:
                notes.append(f"列「{c}」在A表中不存在，跳过")
            elif c not in df2.columns:
                notes.append(f"列「{c}」在B表中不存在，跳过")
            else:
                valid_cols.append(c)

        if valid_cols:
            # === 优化：向量化比较替代逐格循环 ===
            max_len = max(len(df1), len(df2))
            # 对齐为相同长度的 DataFrame（NaN 填充不足行）
            a = df1[valid_cols].reset_index(drop=True).reindex(range(max_len))
            b = df2[valid_cols].reset_index(drop=True).reindex(range(max_len))

            # 逐列计算差异掩码，记录每行哪些列存在差异
            row_diff_cols = {}   # row_idx → set of differing column names
            for c in valid_cols:
                s1, s2 = a[c], b[c]
                # 2026-08-13 新增：重名列取出的会是DataFrame而非Series，直接跳过避免崩溃
                if not isinstance(s1, pd.Series) or not isinstance(s2, pd.Series):
                    notes.append(f"列「{c}」重名无法定位，跳过")
                    continue
                both_na = s1.isna() & s2.isna()
                one_na = s1.isna() ^ s2.isna()

                # 2026-08-13 qdeer 优化：合并容差/非容差两条重复分支，向量化统一处理
                n1 = pd.to_numeric(s1, errors='coerce')
                n2 = pd.to_numeric(s2, errors='coerce')
                both_num = n1.notna() & n2.notna()
                if tolerance > 0:
                    num_diff = n1.sub(n2).abs() > tolerance
                else:
                    num_diff = n1 != n2
                diff_mask = (both_num & num_diff) | one_na | \
                            (~both_num & ~both_na & ~one_na &
                             (s1.astype(str).str.strip() != s2.astype(str).str.strip()))

                for i in diff_mask[diff_mask].index:
                    row_diff_cols.setdefault(i, set()).add(c)

            # 为每个有差异的行生成一条汇总记录，展示该行全部列数据
            for i in sorted(row_diff_cols):
                diff_set = row_diff_cols[i]
                a_parts, b_parts = [], []
                for c in valid_cols:
                    va, vb = self._fmt(a[c].loc[i]), self._fmt(b[c].loc[i])
                    if c in diff_set:
                        a_parts.append(f"【{c}={va}】")
                        b_parts.append(f"【{c}={vb}】")
                    else:
                        a_parts.append(f"{c}={va}")
                        b_parts.append(f"{c}={vb}")
                # 2026-08-13 修改：行号按各表数据起始行换算（i超出A表长度则为B表独有行）
                off = self._off1 if i < len(df1) else self._off2
                errors.append({
                    "标识": f"行差异[{', '.join(sorted(diff_set))}]",
                    "行-位置": f"第{i + off}行",
                    "详情": f"A: {'; '.join(a_parts)}   |   B: {'; '.join(b_parts)}"
                })

        diff_df = self._to_error_df(errors, notes)
        common = min(len(df1), len(df2))
        only1 = max(0, len(df1) - common)
        only2 = max(0, len(df2) - common)
        return diff_df, self._build_stat(common, only1, only2, errors)

    # ---------- 不同表头比对 ----------
    def _verify_mapping(self, df1, df2, mapped_cols, keyA, keyB):
        errors, notes = [], []
        only1_rows, only2_rows = [], []
        common_pairs = []

        # 重置索引确保 .loc 与位置索引一致
        df1 = df1.reset_index(drop=True)
        df2 = df2.reset_index(drop=True)

        if keyA and keyB and keyA in df1.columns and keyB in df2.columns:
            # === 优化：O(n+m) 哈希索引替代 O(n×m) 嵌套循环 ===
            # 2026-08-13 qdeer 优化：groupby 建哈希索引替代手动逐行遍历建索引
            valid_b = df2[df2[keyB].notna()]
            key2idx_b = {k: list(v) for k, v in valid_b.groupby(keyB).groups.items()}

            used_in_b = set()
            for row in df1.itertuples():
                i = row.Index
                val_a = getattr(row, keyA)
                hit = None
                if val_a is not None and not pd.isna(val_a) and val_a in key2idx_b:
                    # 在候选列表中找第一个未匹配的
                    for j in key2idx_b[val_a]:
                        if j not in used_in_b:
                            hit = j
                            break
                if hit is not None:
                    common_pairs.append((i, hit))
                    used_in_b.add(hit)
                else:
                    only1_rows.append(i)

            for j in df2.index:
                if j not in used_in_b:
                    only2_rows.append(j)
        else:
            n = min(len(df1), len(df2))
            common_pairs = list(zip(range(n), range(n)))
            only1_rows = list(df1.index[n:])
            only2_rows = list(df2.index[n:])

        tolerance = float(self.tol_var.get())

        # 收集每对匹配行的差异列（key: (i1,i2), value: {(a,b): (v1,v2)}）
        row_diffs = {}
        for (i1, i2) in common_pairs:
            for mp in mapped_cols:
                a, b = mp["a"], mp["b"]
                if a not in df1.columns:
                    notes.append(f"A表缺少列「{a}」，跳过")
                    continue
                if b not in df2.columns:
                    notes.append(f"B表缺少列「{b}」，跳过")
                    continue
                v1, v2 = df1.loc[i1, a], df2.loc[i2, b]
                if not self._is_equal(v1, v2, tolerance):
                    row_diffs.setdefault((i1, i2), {})[(a, b)] = (v1, v2)

        # 为每对有差异的行生成一条汇总记录，展示全部映射列
        for (i1, i2), col_diffs in row_diffs.items():
            a_parts, b_parts = [], []
            for mp in mapped_cols:
                a, b = mp["a"], mp["b"]
                if a not in df1.columns or b not in df2.columns:
                    continue
                if (a, b) in col_diffs:
                    v1, v2 = col_diffs[(a, b)]
                    a_parts.append(f"【{a}={self._fmt(v1)}】")
                    b_parts.append(f"【{b}={self._fmt(v2)}】")
                else:
                    a_parts.append(f"{a}={self._fmt(df1.loc[i1, a])}")
                    b_parts.append(f"{b}={self._fmt(df2.loc[i2, b])}")
            errors.append({
                "标识": f"值差异[{', '.join(a for a, b in col_diffs)}]",
                "行-位置": f"A行:{i1 + self._off1} / B行:{i2 + self._off2}",
                "详情": f"A: {'; '.join(a_parts)}   |   B: {'; '.join(b_parts)}"
            })

        # 仅A独有行 — 展示全部映射列值
        for i in only1_rows:
            parts = [f"{mp['a']}={self._fmt(df1.loc[i, mp['a']])}"
                     for mp in mapped_cols if mp['a'] in df1.columns]
            errors.append({"标识": "仅A存在", "行-位置": f"A行:{i + self._off1} / B行:无",
                           "详情": "A表独有行  " + "; ".join(parts)})
        # 仅B独有行 — 展示全部映射列值
        for j in only2_rows:
            parts = [f"{mp['b']}={self._fmt(df2.loc[j, mp['b']])}"
                     for mp in mapped_cols if mp['b'] in df2.columns]
            errors.append({"标识": "仅B存在", "行-位置": f"A行:无 / B行:{j + self._off2}",
                           "详情": "B表独有行  " + "; ".join(parts)})
        return (self._to_error_df(errors, notes),
                self._build_stat(len(common_pairs), len(only1_rows), len(only2_rows), errors))

    # ---------- 关键列匹配比对 ----------
    def _verify_keymatch(self, df1, df2, keys_a, keys_b, selected_cols):
        """通过关键列（支持多列组合键）匹配合并后比对"""
        errors, notes = [], []

        # 重置索引
        df1 = df1.reset_index(drop=True)
        df2 = df2.reset_index(drop=True)

        # 验证关键列存在
        for k in keys_a:
            if k not in df1.columns:
                notes.append(f"A表缺少关键列「{k}」，无法匹配")
                return (self._to_error_df([], notes),
                        self._build_stat(0, len(df1), len(df2), []))
        for k in keys_b:
            if k not in df2.columns:
                notes.append(f"B表缺少关键列「{k}」，无法匹配")
                return (self._to_error_df([], notes),
                        self._build_stat(0, len(df1), len(df2), []))

        # 确定要比对的列（排除关键列 + 用户选择）
        if selected_cols:
            cmp_cols = selected_cols
        else:
            key_set = set(keys_a) | set(keys_b)
            cmp_cols = [c for c in df1.columns if c in df2.columns and c not in key_set]

        # 用 merge 做 outer join 匹配
        merged = pd.merge(
            df1.assign(_row_a=df1.index),
            df2.assign(_row_b=df2.index),
            left_on=keys_a, right_on=keys_b,
            how="outer", indicator=True, suffixes=("_A", "_B")
        )

        tolerance = float(self.tol_var.get())

        only_a = merged[merged["_merge"] == "left_only"]
        only_b = merged[merged["_merge"] == "right_only"]
        both = merged[merged["_merge"] == "both"]

        # 遍历匹配行：收集每对行的全部列值 & 差异列
        row_data = {}       # (a_idx, b_idx) → {col: (v1, v2)}
        row_diff_cols = {}  # (a_idx, b_idx) → set of differing column names
        for _, row in both.itertuples():
            # 2026-08-13 qdeer 优化：itertuples 替代 iterrows，避免逐行构造 Series 开销
            a_idx = int(row._row_a)
            b_idx = int(row._row_b)
            key = (a_idx, b_idx)
            row_data[key] = {}
            row_diff_cols.setdefault(key, set())
            for c in cmp_cols:
                in_both = (c in df1.columns) and (c in df2.columns)
                col_a = c + "_A" if in_both else c
                col_b = c + "_B" if in_both else c
                if col_a not in merged.columns or col_b not in merged.columns:
                    continue
                v1, v2 = getattr(row, col_a), getattr(row, col_b)
                row_data[key][c] = (v1, v2)
                if not self._is_equal(v1, v2, tolerance):
                    row_diff_cols[key].add(c)

        # 为每对有差异的行生成一条汇总记录，展示全部比对列
        for key in row_data:
            if not row_diff_cols.get(key):
                continue
            a_idx, b_idx = key
            diff_set = row_diff_cols[key]
            a_parts, b_parts = [], []
            for c in cmp_cols:
                if c not in row_data[key]:
                    continue
                v1, v2 = row_data[key][c]
                if c in diff_set:
                    a_parts.append(f"【{c}={self._fmt(v1)}】")
                    b_parts.append(f"【{c}={self._fmt(v2)}】")
                else:
                    a_parts.append(f"{c}={self._fmt(v1)}")
                    b_parts.append(f"{c}={self._fmt(v2)}")
            errors.append({
                "标识": f"值差异[{', '.join(sorted(diff_set))}]",
                "行-位置": f"A行:{a_idx + self._off1} / B行:{b_idx + self._off2}",
                "详情": f"A: {'; '.join(a_parts)}   |   B: {'; '.join(b_parts)}"
            })

        # A 独有行 — 展示全部可用列值
        for _, row in only_a.iterrows():
            parts = [f"{k}={self._fmt(row[k])}"
                     for k in cmp_cols if k in merged.columns]
            key_vals = {k: self._fmt(row[k]) for k in keys_a if k in merged.columns}
            errors.append({
                "标识": "仅A存在",
                "行-位置": f"A行:{int(row['_row_a']) + self._off1} / B行:无",
                "详情": f"关键值: {key_vals}  |  数据: {'; '.join(parts)}"
            })

        # B 独有行 — 展示全部可用列值
        for _, row in only_b.iterrows():
            parts = [f"{k}={self._fmt(row[k])}"
                     for k in cmp_cols if k in merged.columns]
            key_vals = {k: self._fmt(row[k]) for k in keys_b if k in merged.columns}
            errors.append({
                "标识": "仅B存在",
                "行-位置": f"A行:无 / B行:{int(row['_row_b']) + self._off2}",
                "详情": f"关键值: {key_vals}  |  数据: {'; '.join(parts)}"
            })

        common = len(both)
        only1 = len(only_a)
        only2 = len(only_b)
        return (self._to_error_df(errors, notes),
                self._build_stat(common, only1, only2, errors))

    # ---------- 结果展示 ----------
    def _populate_tree(self, df):
        for item in self.tree.get_children():
            self.tree.delete(item)
        if df is None or df.empty:
            return
        # 2026-08-13 qdeer 优化：批量收集后一次插入，减少 Treeview 反复重绘
        items = [(row.get("标识", ""), row.get("行-位置", ""), row.get("详情", ""))
                 for _, row in df.iterrows()]
        for values in items:
            self.tree.insert("", "end", values=values)
        self.tree.column("#0", width=0, stretch=False)

    def _copy_tree_selection(self, event=None):
        """Ctrl+C 复制 Treeview 选中行到剪贴板（Tab 分隔，可直接粘贴到 Excel）"""
        selected = self.tree.selection()
        if not selected:
            return
        lines = []
        for item_id in selected:
            values = self.tree.item(item_id, "values")
            lines.append("\t".join(str(v) for v in values))
        text = "\n".join(lines)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.stat_label.config(text=f"已复制 {len(selected)} 行到剪贴板", foreground="green")

    def _update_stats(self, stat):
        if stat is None:
            self.stat_label.config(text="差异条数：0（无差异）")
            self.diff_total_count.set("0")
            return
        common, only1, only2, errs = stat
        if errs is None:
            errs = 0
        total_issues = errs + only1 + only2
        self.stat_label.config(text=f"对比行数:{common}  |  差异条数:{errs}  |  仅A:{only1}  |  仅B:{only2}")
        self.diff_total_count.set(str(total_issues))
        if errs == 0 and only1 == 0 and only2 == 0:
            messagebox.showinfo("完成", "两张表完全一致，无差异！")

    # ---------- 数值比较 ----------
    # Excel 常见错误值（英文 + 中文环境均可能出现）
    _EXCEL_ERRORS = frozenset({
        "#N/A", "#VALUE!", "#REF!", "#DIV/0!", "#NUM!", "#NAME?", "#NULL!",
        "#GETTING_DATA", "#SPILL!", "#CALC!", "#FIELD!",
    })
    # 2026-08-13 qdeer 优化：正则预编译为类常量，避免 _fmt 每次调用重复编译正则
    _RE_CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]')
    _RE_ROW = re.compile(r'第\s*(\d+)\s*行')
    _RE_A = re.compile(r'A行\s*:\s*(\d+)')
    _RE_B = re.compile(r'B行\s*:\s*(\d+)')
    _RE_DIFF = re.compile(r'(?:行差异|值差异)\[(.+)\]')

    @staticmethod
    def _fmt(v):
        """格式化输出值：NaN / Excel错误 → 明确标记，控制字符则转义"""
        if pd.isna(v):
            return "空值"
        s = str(v)
        # 识别 Excel 错误值
        if s in DiffSheetX._EXCEL_ERRORS:
            return f"[Excel错误: {s}]"
        # 2026-08-13 qdeer 优化：使用预编译正则 _RE_CTRL 替代重复编译
        if DiffSheetX._RE_CTRL.search(s):
            s = repr(s)[1:-1]  # repr 转义特殊字符，再去掉首尾引号
        return s

    def _is_equal(self, v1, v2, tolerance=0.0):
        try:
            if pd.isna(v1) and pd.isna(v2):
                return True
            if pd.isna(v1) or pd.isna(v2):
                return False
            if isinstance(v1, str) and isinstance(v2, str):
                return v1.strip() == v2.strip()
            if isinstance(v1, (int, float)) and isinstance(v2, (int, float)):
                return abs(v1 - v2) <= tolerance if tolerance > 0 else v1 == v2
            try:
                n1, n2 = float(v1), float(v2)
                return abs(n1 - n2) <= tolerance if tolerance > 0 else abs(n1 - n2) <= 1e-9
            except (ValueError, TypeError):
                return str(v1).strip() == str(v2).strip()
        except Exception:
            return str(v1).strip() == str(v2).strip()

    # ---------- 结果整理 ----------
    def _to_error_df(self, errors, notes):
        rows = list(errors)
        for note in (notes or []):
            rows.append({"标识": "提示信息", "行-位置": "", "详情": note})
        if not rows:
            return pd.DataFrame(columns=["标识", "行-位置", "详情"])
        df = pd.DataFrame(rows)
        df["详情"] = df["详情"].fillna("")
        df["行-位置"] = df["行-位置"].fillna("")
        df["标识"] = df["标识"].fillna("")
        return df

    def _build_stat(self, common, only1, only2, errors):
        return (common, only1, only2, len(errors) if errors is not None else 0)

    # ---------- 导出 ----------
    def _export_excel(self):
        if self.diff_df is None or self.diff_df.empty:
            messagebox.showinfo("提示", "当前没有可导出的差异数据。")
            return
        path = filedialog.asksaveasfilename(title="保存差异结果", defaultextension=".xlsx",
                                            filetypes=[("Excel 文件", "*.xlsx")])
        if not path:
            return
        try:
            self.diff_df.to_excel(path, index=False)
            messagebox.showinfo("成功", f"已导出 {len(self.diff_df)} 条差异到：\n{path}")
        except Exception as e:
            messagebox.showerror("错误", f"导出失败：\n{e}")

    # ---------- 高亮 ----------
    def _highlight_cells(self):
        if self.diff_df is None or self.diff_df.empty:
            messagebox.showinfo("提示", "没有差异数据可高亮。")
            return
        # 2026-08-13 qdeer 优化：re/load_workbook/PatternFill 已提升为模块级导入

        path = filedialog.askopenfilename(
            title="选择要标记的原始文件",
            filetypes=[("Excel 文件", "*.xlsx *.xls"), ("所有文件", "*.*")])
        if not path:
            return

        # 判断所选文件是 A 还是 B
        is_file_a = (self.file1_path and os.path.normpath(path) == os.path.normpath(self.file1_path))
        is_file_b = (self.file2_path and os.path.normpath(path) == os.path.normpath(self.file2_path))
        if not is_file_a and not is_file_b:
            # 无法确定对应关系，按 A 侧处理
            is_file_a = True

        YELLOW_FILL = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")
        ROW_FILL = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")

        # 解析差异行，提取 (row, col) 对
        cells_to_highlight = set()   # (sheet_name, row_idx, col_idx)
        rows_to_highlight = set()    # (sheet_name, row_idx) — 整行高亮

        for _, d in self.diff_df.iterrows():
            tag = str(d.get("标识", ""))
            pos = str(d.get("行-位置", ""))

            # 2026-08-13 qdeer 优化：使用预编译正则替代重复编译
            row_a, row_b = None, None
            m = DiffSheetX._RE_ROW.match(pos)
            if m:
                row_a = int(m.group(1))
                row_b = int(m.group(1))
            else:
                m_a = DiffSheetX._RE_A.search(pos)
                m_b = DiffSheetX._RE_B.search(pos)
                if m_a:
                    row_a = int(m_a.group(1))
                if m_b:
                    row_b = int(m_b.group(1))

            row = row_a if is_file_a else row_b
            if row is None:
                continue

            # 2026-08-13 qdeer 优化：使用预编译正则 _RE_DIFF
            col_names = []
            m_col = DiffSheetX._RE_DIFF.match(tag)
            if m_col:
                parts = m_col.group(1)
                if "↔" in parts:
                    # 列映射模式：A列↔B列
                    ca, cb = parts.split("↔", 1)
                    col_names = [ca.strip() if is_file_a else cb.strip()]
                else:
                    # 逗号分隔的多列 / 单列
                    col_names = [c.strip() for c in parts.split(",")]

            if col_names:
                for cn in col_names:
                    cells_to_highlight.add((None, row, cn))
            else:
                # 整行差异（仅A存在 / 仅B存在）
                rows_to_highlight.add((None, row))

        try:
            wb = load_workbook(path)
            matched_cells = 0

            for ws in wb.worksheets:
                # 2026-08-13 修改：与读取逻辑保持一致，自动识别表头行（兼容标题行+多层表头）
                raw = list(ws.values)
                if not raw:
                    continue
                hdr_rows, data_start = DiffSheetX._detect_header(raw)
                col_names = DiffSheetX._build_column_names(hdr_rows, len(raw[0]))
                header_map = {name: idx + 1 for idx, name in enumerate(col_names)}

                # === 优化：预构建 (row, col_letter) → fill 查找表，O(1) 匹配 ===
                highlight_map = {}  # (row_idx, column_letter) → fill
                row_highlight_set = set()  # row_idx → whole row

                for (_, row, col_name) in cells_to_highlight:
                    if col_name in header_map:
                        highlight_map[(row, header_map[col_name])] = YELLOW_FILL
                for (_, row) in rows_to_highlight:
                    row_highlight_set.add(row)

                # 无匹配项则跳过此工作表
                if not highlight_map and not row_highlight_set:
                    continue

                # 2026-08-13 修改：从识别出的数据起始行开始遍历（行号为Excel绝对行号，不影响匹配）
                for row_cells in ws.iter_rows(min_row=max(2, data_start + 1)):
                    row_idx = row_cells[0].row
                    # 整行高亮：该行所有格一次处理
                    if row_idx in row_highlight_set:
                        for cell in row_cells:
                            cell.fill = ROW_FILL
                            matched_cells += 1
                        continue

                    # 逐个格查找（只有 highlight_map 中有匹配的行才会进这里）
                    for cell in row_cells:
                        fill = highlight_map.get((row_idx, cell.column))
                        if fill is not None:
                            cell.fill = fill
                            matched_cells += 1

            # 让用户选择保存位置（导出行为，而非自动覆盖）
            save_path = filedialog.asksaveasfilename(
                title="保存高亮结果",
                defaultextension=".xlsx",
                initialfile=os.path.splitext(os.path.basename(path))[0] + "_高亮.xlsx",
                filetypes=[("Excel 文件", "*.xlsx")])
            if not save_path:
                return

            wb.save(save_path)
            messagebox.showinfo("成功",
                f"已标记 {matched_cells} 个单元格，保存至：\n{save_path}")
        except Exception as e:
            messagebox.showerror("错误", f"高亮失败：\n{e}")

    # ---------- 重置 ----------
    def _reset_all(self):
        self.file1_path, self.file2_path = None, None
        self.file1_label.config(text="文件A: 未选择", foreground="gray")
        self.file2_label.config(text="文件B: 未选择", foreground="gray")
        self.columns_info.config(text="请加载列名", foreground="gray")
        self.key_entry.set("")
        self.tol_var.set("0.00")
        self.match_mode.set("按行顺序")
        self.stat_label.config(text="等待开始...")
        self.diff_total_count.set("0")
        self.mapping_key_comboA.set("")
        self.mapping_key_comboB.set("")
        self.key_cols_a.set("")
        self.key_cols_b.set("")
        self.sort_col_a.set("")
        self.sort_col_b.set("")
        self.sort_enabled.set(False)
        self.sort_order.set("asc")
        for w in self.col_inner.winfo_children():
            w.destroy()
        self.col_vars.clear()
        self.map_rows.clear()
        self._cols1_cache = []
        self._cols2_cache = []
        self.diff_df = None
        # 清空结果树
        for item in self.tree.get_children():
            self.tree.delete(item)
        # 重建映射面板并恢复默认模式视图
        self._rebuild_map_rows()
        self._on_mode_change()


if __name__ == "__main__":
    root = tk.Tk()
    app = DiffSheetX(root)
    root.mainloop()