"""eD2K 网络搜索窗口：直连 eDonkey 服务器检索 ed2k 链接，一键复制。

与磁力搜索相互独立：ed2k 资源没有 BT infohash，不进本地索引管线，
结果即搜即用（复制链接到 eMule/迅雷/115 等下载器）。
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import ed2k

_COLS = ["文件名", "大小", "可用源", "完整源", "服务器"]
_MAX_ROWS = 1000

# 大小预设（字节；0 = 不限）
_SIZE_PRESETS = (
    ("不限", 0), ("100 MB", 100 * 1024**2), ("500 MB", 500 * 1024**2),
    ("1 GB", 1024**3), ("2 GB", 2 * 1024**3), ("4 GB", 4 * 1024**3),
    ("10 GB", 10 * 1024**3), ("50 GB", 50 * 1024**3),
)
_COUNT_PRESETS = (100, 300, 500, 1000)


class _SortItem(QTableWidgetItem):
    """带数值排序键的表格项。

    "2.1GB"/"9" 这类显示文本按字典序排会错乱（9 > 10），排序必须比底层数值。
    """

    def __init__(self, text: str, key):
        super().__init__(text)
        self._key = key

    def __lt__(self, other):
        try:
            return self._key < other._key
        except (AttributeError, TypeError):
            return super().__lt__(other)


def _num_item(text: str, key) -> _SortItem:
    it = _SortItem(text, key)
    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    return it


class Ed2kWindow(QDialog):
    done = Signal(int, list, str)  # 轮次, 结果, 错误文本

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("🔗 eD2K 网络搜索")
        self.resize(980, 640)
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ed2k")
        self._token = 0
        self._results: list[dict] = []
        self.done.connect(self._on_done)

        v = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.qedit = QLineEdit(placeholderText="输入关键词搜索 eD2K 网络（eMule 资源）…")
        self.qedit.returnPressed.connect(self.do_search)
        btn = QPushButton("搜索")
        btn.setObjectName("primaryBtn")
        btn.clicked.connect(self.do_search)
        tip = QLabel("ed2k:// 链接可粘贴到 eMule / 迅雷 / 115 网盘下载")
        tip.setStyleSheet("color: #77778a;")
        bar.addWidget(self.qedit, 1)
        bar.addWidget(btn)
        bar.addWidget(tip)
        v.addLayout(bar)

        # 过滤栏：大小范围（下推给服务器过滤，省流量）+ 结果数量
        fbar = QHBoxLayout()
        fbar.addWidget(QLabel("大小"))
        self.min_size_box = QComboBox()
        for label, val in _SIZE_PRESETS:
            self.min_size_box.addItem(("≥ " + label) if val else "不限", val)
        fbar.addWidget(self.min_size_box)
        fbar.addWidget(QLabel("~"))
        self.max_size_box = QComboBox()
        for label, val in _SIZE_PRESETS:
            self.max_size_box.addItem(("≤ " + label) if val else "不限", val)
        fbar.addWidget(self.max_size_box)
        fbar.addWidget(QLabel("数量"))
        self.count_box = QComboBox()
        for n in _COUNT_PRESETS:
            self.count_box.addItem(str(n), n)
        self.count_box.setCurrentIndex(1)  # 默认 300
        fbar.addWidget(self.count_box)
        fbar.addStretch(1)
        v.addLayout(fbar)

        splitter = QSplitter(Qt.Vertical)

        self.table = QTableWidget(0, len(_COLS))
        self.table.setHorizontalHeaderLabels(_COLS)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._on_select)
        splitter.addWidget(self.table)

        d = QWidget()
        dv = QVBoxLayout(d)
        dv.setContentsMargins(4, 2, 4, 2)
        self.detail_lbl = QLabel("选中结果查看 ed2k 链接")
        self.detail_lbl.setWordWrap(True)
        self.detail_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        dv.addWidget(self.detail_lbl)
        copy = QPushButton("📋 复制 ed2k 链接")
        copy.setObjectName("primaryBtn")
        copy.clicked.connect(self._copy_selected)
        open_ext = QPushButton("📂 用 eMule/aMule 打开")
        open_ext.setToolTip("转交本机已关联 ed2k:// 协议的客户端（通常是已安装的 eMule/aMule）下载")
        open_ext.clicked.connect(self._open_selected_external)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(open_ext)
        row.addWidget(copy)
        dv.addLayout(row)
        splitter.addWidget(d)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 1)
        v.addWidget(splitter, 1)

        self.status = QLabel("直连 eDonkey 服务器网络检索，无需代理；服务器列表每小时自动更新")
        v.addWidget(self.status)

    # ---------- 搜索 ----------

    def do_search(self) -> None:
        q = self.qedit.text().strip()
        min_size = self.min_size_box.currentData() or 0
        max_size = self.max_size_box.currentData() or 0
        if min_size and max_size and min_size > max_size:
            self.status.setText("大小范围无效：下限不能大于上限")
            return
        if not q and not (min_size or max_size):
            self.status.setText("输入关键词，或选择大小范围后点搜索")
            return
        self._token += 1
        token = self._token
        limit = self.count_box.currentData() or 300
        self.table.setRowCount(0)
        rng = (f"，大小 {min_size / 1024**3:.1f}GB~{max_size / 1024**3:.1f}GB"
               if min_size and max_size else
               (f"，≥{min_size / 1024**3:.1f}GB" if min_size else
                (f"，≤{max_size / 1024**3:.1f}GB" if max_size else "")))
        if not q and (min_size or max_size):
            rng += "（无关键词：按大小浏览网络，结果有限）"
        self.status.setText(
            f"正在连接 eDonkey 服务器网络…（目标 {limit} 条{rng}）")
        self._pool.submit(self._search_task, token, q, min_size, max_size, limit)

    def _search_task(self, token: int, q: str, min_size: int, max_size: int,
                     limit: int) -> None:
        try:
            rows = ed2k.search(q, timeout=15.0, max_results=limit,
                               min_size=min_size, max_size=max_size)
            self.done.emit(token, rows, "")
        except Exception as e:  # 兜底：协议层保证不抛，这里只防未知错误
            self.done.emit(token, [], f"{type(e).__name__}: {e}")

    def _on_done(self, token: int, rows: list, err: str) -> None:
        if token != self._token:
            return
        self._results = rows[:_MAX_ROWS]
        # 填充期间必须关排序，否则边插边排结果错乱；填完恢复并按可用源排
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self._results))
        for i, r in enumerate(self._results):
            name = QTableWidgetItem(r["name"])
            name.setToolTip(r["name"])
            # 行→原始结果的映射存在数据里：表头排序后行号≠_results 下标
            name.setData(Qt.UserRole, i)
            self.table.setItem(i, 0, name)
            self.table.setItem(i, 1, _num_item(_human(r["size"]), r["size"]))
            self.table.setItem(i, 2, _num_item(str(r["sources"]), r["sources"]))
            self.table.setItem(i, 3, _num_item(str(r["complete"]), r["complete"]))
            self.table.setItem(i, 4, QTableWidgetItem(r["server"]))
        self.table.setSortingEnabled(True)
        self.table.sortItems(2, Qt.DescendingOrder)  # 默认按可用源
        if err:
            self.status.setText(f"搜索失败: {err}")
        elif self._results:
            self.status.setText(
                f"共 {len(self._results)} 条结果 · 点表头可按 大小/源数/名称/服务器 排序")
        else:
            self.status.setText("没有找到结果——试试更短的关键词（网络按名称分词匹配）")

    # ---------- 操作 ----------

    def _selected(self) -> dict | None:
        row = self.table.currentRow()
        it = self.table.item(row, 0)
        if it is None:
            return None
        idx = it.data(Qt.UserRole)
        if idx is None or not (0 <= idx < len(self._results)):
            return None
        return self._results[idx]

    def _on_select(self) -> None:
        r = self._selected()
        if r:
            self.detail_lbl.setText(ed2k.ed2k_link(r["name"], r["size"], r["hash"]))

    def _copy_selected(self) -> None:
        r = self._selected()
        if not r:
            self.status.setText("先选中一条结果")
            return
        link = ed2k.ed2k_link(r["name"], r["size"], r["hash"])
        QGuiApplication.clipboard().setText(link)
        self.status.setText(f"已复制 ed2k 链接: {r['name'][:50]}")

    def _open_selected_external(self) -> None:
        """第二阶段方案（见 RESEARCH_v2_builtin_downloader.md §2.3）：不自研 ed2k
        文件传输协议，检测本机是否关联 ed2k:// 协议，有就转交系统默认客户端
        （通常是已安装的 eMule/aMule），没有则给出友好提示而不是报错崩溃。
        """
        r = self._selected()
        if not r:
            self.status.setText("先选中一条结果")
            return
        link = ed2k.ed2k_link(r["name"], r["size"], r["hash"])
        if not ed2k.has_ed2k_handler():
            QMessageBox.information(
                self, "未检测到 ed2k 客户端",
                "未检测到本机已关联 ed2k:// 协议的客户端。\n"
                "请先安装 eMule 或 aMule 后再试；也可以点击「复制 ed2k 链接」，"
                "手动粘贴到下载工具中。")
            return
        if not self._open_url_raw(link):
            QMessageBox.warning(
                self, "打开失败",
                "未能把链接转交给系统默认的 ed2k 客户端，请改用「复制 ed2k 链接」。")
            return
        self.status.setText(f"已交给 eMule/aMule 打开: {r['name'][:50]}")

    @staticmethod
    def _open_url_raw(link: str) -> bool:
        """ed2k:// 链接用 `|` 分隔字段，QUrl 的严格解析会把它判定为非法 URL
        （实测 QUrl("ed2k://|file|...").toString() 直接返回空串），导致
        QDesktopServices.openUrl 静默打开失败。Windows 下改用 os.startfile
        做 ShellExecute——与系统注册的协议处理器直接交互，不经过 QUrl 的合法性
        校验；其他平台仍走 QDesktopServices（没有 | 这类问题的链接则两者等价）。
        """
        if sys.platform == "win32":
            try:
                os.startfile(link)  # noqa: S606 —— 链接是本程序自己构造的 ed2k 搜索结果
                return True
            except OSError:
                return False
        return bool(QDesktopServices.openUrl(QUrl(link)))

    def closeEvent(self, event) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
        event.accept()


def _human(n: int) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f}{unit}" if unit != "B" else f"{int(n)}B"
        n /= 1024
    return f"{n:.1f}PB"
