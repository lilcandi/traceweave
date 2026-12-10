"""字幕搜索对话框：多源并发检索，srt 直链下载 / 详情页浏览器打开。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import config, subs
from ..sources.base import SearchSource

_COLS = ["标题", "语言", "来源", "操作"]


class SubsDialog(QDialog):
    found = Signal(int, list)  # token, 结果
    dl_done = Signal(str)      # 下载结果文本（工作线程 → GUI 线程）

    def __init__(self, query: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("字幕搜索")
        self.resize(860, 520)
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="subs")
        self._token = 0
        self.found.connect(self._on_found)

        v = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.qedit = QLineEdit(query, placeholderText="输入影视名称搜索字幕…")
        self.qedit.returnPressed.connect(self.do_search)
        self.src_box = QComboBox()
        self.src_box.addItem("全部源", None)
        for s in subs.SOURCES:
            self.src_box.addItem(s.name, s.id)
        btn = QPushButton("搜索")
        btn.setObjectName("primaryBtn")
        btn.clicked.connect(self.do_search)
        bar.addWidget(self.qedit, 1)
        bar.addWidget(self.src_box)
        bar.addWidget(btn)
        v.addLayout(bar)

        tip = QLabel("SubtitleCat：点「下载」直接保存 .srt；"
                     "SubHD / 射手网：点「下载」自动打开其下载页（这两站需在浏览器登录一次）。")
        tip.setWordWrap(True)
        v.addWidget(tip)

        self.table = QTableWidget(0, len(_COLS))
        self.table.setHorizontalHeaderLabels(_COLS)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        v.addWidget(self.table, 1)

        self.status = QLabel("输入名称后点搜索")
        self.dl_done.connect(self.status.setText)
        v.addWidget(self.status)
        if query:
            self.do_search()

    def do_search(self) -> None:
        q = self.qedit.text().strip()
        if not q:
            return
        self._token += 1
        token = self._token
        self.table.setRowCount(0)
        self.status.setText("搜索中…")
        sid = self.src_box.currentData()
        enabled = {sid: True} if sid else None
        self._pool.submit(self._search_task, token, q, enabled)

    def _search_task(self, token: int, q: str, enabled) -> None:
        try:
            results = subs.search_all(
                q, timeout=float(config.load().get("web_timeout", 12)),
                enabled=enabled)
        except Exception as e:
            results = []  # 失败也要回 UI：否则界面永远停在"搜索中…"
            self.dl_done.emit(f"搜索失败: {type(e).__name__}: {e}")
        self.found.emit(token, results)

    def _on_found(self, token: int, results: list) -> None:
        if token != self._token:
            return
        self.table.setRowCount(len(results))
        for i, r in enumerate(results):
            self.table.setItem(i, 0, QTableWidgetItem(r["title"]))
            self.table.setItem(i, 1, QTableWidgetItem(r["lang"] or "—"))
            self.table.setItem(i, 2, QTableWidgetItem(r["site"]))
            self.table.setCellWidget(i, 3, self._make_ops(r))
        if results:
            self.status.setText(f"共 {len(results)} 条字幕")
        else:
            self.status.setText("没有找到字幕，换个说法或换源试试")

    def _make_ops(self, r: dict) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(2, 2, 2, 2)
        btn_dl = QPushButton("下载")
        if r["srt"]:
            btn_dl.setToolTip("直链下载 .srt 字幕文件")
            btn_dl.clicked.connect(lambda _=False, u=r["srt"], t=r["title"]: self._download(u, t))
        elif r["site"] == "subhd":
            # /a/{code} → /down/{code}：站点要求登录后才能取文件
            down_url = r["detail"].replace("/a/", "/down/")
            btn_dl.setToolTip("该站需登录下载：将为你打开下载页（浏览器登录一次即可长期一键下载）")
            btn_dl.clicked.connect(lambda _=False, u=down_url: QDesktopServices.openUrl(QUrl(u)))
        else:
            btn_dl.setToolTip("该站需登录下载：将为你打开详情页")
            btn_dl.clicked.connect(lambda _=False, u=r["detail"]: QDesktopServices.openUrl(QUrl(u)))
        h.addWidget(btn_dl)
        btn_open = QPushButton("详情")
        btn_open.setToolTip("在浏览器中打开字幕详情页")
        btn_open.clicked.connect(lambda _=False, u=r["detail"]: QDesktopServices.openUrl(QUrl(u)))
        h.addWidget(btn_open)
        h.addStretch(1)
        return w

    def _download(self, srt_url: str, title: str) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "保存字幕", f"{title[:60]}.srt", "字幕 (*.srt)")
        if not path:
            return
        self.status.setText("下载中…")
        # 网络下载放线程池：直接在 GUI 线程里阻塞会整个窗口卡死
        self._pool.submit(self._download_task, srt_url, path)

    def _download_task(self, srt_url: str, path: str) -> None:
        try:
            data = SearchSource.http_get_bytes(srt_url, 25)
            with open(path, "wb") as f:
                f.write(data)
        except OSError as e:
            self.dl_done.emit(f"下载失败: {e}")
            return
        self.dl_done.emit(f"字幕已保存: {path}")

    def closeEvent(self, event) -> None:
        # 不收尾的话 worker 线程非 daemon，反复开关对话框线程持续累积，
        # 下载中的任务在窗口关闭后仍继续写文件
        self._pool.shutdown(wait=False, cancel_futures=True)
        event.accept()
