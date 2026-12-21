"""下载管理对话框：展示内置下载器（magent/downloader.py）的任务队列。

与 health_dialog.py/subs_dialog.py 同为"独立 QDialog + QTableWidget"范式，但跨线程
更新方式不同：health_dialog.py 用后台探测线程 + Signal 把结果送回 UI 线程，因为那些
线程会产生新结果；这里的 DownloadWorker 后台线程从不直接触碰 QTableWidget——它只是
把进度写进 SQLite（Storage）和自己的内存态（live_stats()），本对话框改用 QTimer 在
UI 线程自身定时读取这两处数据再刷新表格，同样满足"不能在后台线程操作 QTableWidget"
这条 Qt 硬性要求，不需要额外的 Signal 搬运。
"""
from __future__ import annotations

import os
import subprocess
import sys

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QHeaderView, QLabel, QMenu, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from .. import downloader

_COLS = ["名称", "大小", "进度", "速度", "状态", "保存路径"]
_REFRESH_MS = 1000

_STATE_LABEL = {
    downloader.STATE_QUEUED: "排队中",
    downloader.STATE_DOWNLOADING: "下载中",
    downloader.STATE_PAUSED: "已暂停",
    downloader.STATE_COMPLETED: "已完成",
    downloader.STATE_ERROR: "失败",
}


def _human(n) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}PB"


class DownloadDialog(QDialog):
    """任务列表：名称/大小/进度/速度/状态/保存路径 + 暂停·继续·删除·打开所在文件夹。"""

    def __init__(self, worker, storage, parent=None):
        super().__init__(parent)
        self.setWindowTitle("⬇ 下载管理")
        self.resize(820, 420)
        self.worker = worker
        self.storage = storage
        self._row_task_ids: list[int] = []

        v = QVBoxLayout(self)
        if worker is None or not downloader.HAS_LIBTORRENT:
            warn = QLabel("⚠ 未安装 libtorrent，内置下载器不可用；下方列表仅供查看历史记录。")
            warn.setWordWrap(True)
            v.addWidget(warn)

        self.table = QTableWidget(0, len(_COLS))
        self.table.setHorizontalHeaderLabels(_COLS)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        v.addWidget(self.table, 1)

        bar = QHBoxLayout()
        pause_btn = QPushButton("暂停")
        pause_btn.clicked.connect(self._pause_selected)
        resume_btn = QPushButton("继续")
        resume_btn.clicked.connect(self._resume_selected)
        remove_btn = QPushButton("删除任务")
        remove_btn.clicked.connect(lambda: self._remove_selected(delete_files=False))
        remove_del_btn = QPushButton("删除任务+文件")
        remove_del_btn.clicked.connect(lambda: self._remove_selected(delete_files=True))
        open_folder_btn = QPushButton("打开所在文件夹")
        open_folder_btn.clicked.connect(self._open_folder_selected)
        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self._refresh)
        for w in (pause_btn, resume_btn, remove_btn, remove_del_btn, open_folder_btn):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(refresh_btn)
        v.addLayout(bar)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(_REFRESH_MS)
        self._refresh()

    # ---------- 刷新 ----------

    def _refresh(self) -> None:
        try:
            rows = self.storage.list_download_tasks()
        except Exception:
            rows = []
        live = self.worker.live_stats() if self.worker is not None else {}
        self._row_task_ids = [row["id"] for row in rows]
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            tid = row["id"]
            stats = live.get(tid, {})
            progress = stats.get("progress")
            if progress is None:
                total = row["total_size"] or 0
                progress = (row["downloaded"] / total) if total else 0.0
            rate = stats.get("rate", 0)
            name = row["name"] or row["infohash"]
            size_txt = _human(row["total_size"]) if row["total_size"] else "—"
            prog_txt = f"{progress * 100:.1f}%"
            rate_txt = (f"{_human(rate)}/s"
                       if row["state"] == downloader.STATE_DOWNLOADING else "—")
            state_txt = _STATE_LABEL.get(row["state"], row["state"])
            if row["state"] == downloader.STATE_ERROR and row["error_msg"]:
                state_txt += f"（{row['error_msg'][:40]}）"
            for col, val in enumerate(
                (name, size_txt, prog_txt, rate_txt, state_txt, row["save_path"])):
                item = QTableWidgetItem(val)
                if col == 0:
                    item.setToolTip(name)
                self.table.setItem(i, col, item)

    def _selected_task_ids(self) -> list[int]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self._row_task_ids[r] for r in rows if r < len(self._row_task_ids)]

    # ---------- 操作 ----------

    def _pause_selected(self) -> None:
        if self.worker is None:
            return
        for tid in self._selected_task_ids():
            self.worker.pause(tid)
        self._refresh()

    def _resume_selected(self) -> None:
        if self.worker is None:
            return
        for tid in self._selected_task_ids():
            self.worker.resume(tid)
        self._refresh()

    def _remove_selected(self, delete_files: bool) -> None:
        ids = self._selected_task_ids()
        if not ids or self.worker is None:
            return
        if delete_files:
            ret = QMessageBox.question(
                self, "确认删除",
                f"将删除 {len(ids)} 个任务及其已下载的文件，且不可恢复，确定？")
            if ret != QMessageBox.Yes:
                return
        for tid in ids:
            self.worker.remove(tid, delete_files=delete_files)
        self._refresh()

    def _open_folder_selected(self) -> None:
        ids = self._selected_task_ids()
        if not ids:
            return
        row = self.storage.get_download_task(ids[0])
        if not row:
            return
        path = row["save_path"]
        try:
            if sys.platform == "win32":
                os.startfile(path)  # noqa: S606 — 路径是用户自己在设置里选的下载目录
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as e:
            QMessageBox.warning(self, "打开失败", f"{type(e).__name__}: {e}")

    def _context_menu(self, pos) -> None:
        if not self._selected_task_ids():
            return
        menu = QMenu(self)
        a_pause = menu.addAction("暂停")
        a_resume = menu.addAction("继续")
        a_remove = menu.addAction("删除任务")
        a_remove_del = menu.addAction("删除任务+文件")
        a_folder = menu.addAction("打开所在文件夹")
        act = menu.exec(self.table.viewport().mapToGlobal(pos))
        if act == a_pause:
            self._pause_selected()
        elif act == a_resume:
            self._resume_selected()
        elif act == a_remove:
            self._remove_selected(False)
        elif act == a_remove_del:
            self._remove_selected(True)
        elif act == a_folder:
            self._open_folder_selected()

    def closeEvent(self, event) -> None:
        self._timer.stop()
        event.accept()
