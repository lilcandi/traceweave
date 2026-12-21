"""搜索监控任务管理对话框（v3.0 P0）。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)


class WatchDialog(QDialog):
    """管理关键词监控：添加/删除，显示最近命中与上次通知时间。"""

    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.setWindowTitle("👁 监控任务 — 发现新资源时提醒")
        self.resize(520, 340)
        self.storage = storage
        v = QVBoxLayout(self)

        row = QHBoxLayout()
        self.edit = QLineEdit(placeholderText="输入要持续监控的关键词，如：三体 4K")
        self.edit.returnPressed.connect(self._add)
        add_btn = QPushButton("＋ 添加监控")
        add_btn.clicked.connect(self._add)
        row.addWidget(self.edit, 1)
        row.addWidget(add_btn)
        v.addLayout(row)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["关键词", "命中数", "上次提醒", "操作"])
        self.table.horizontalHeader().setStretchLastSection(True)
        v.addWidget(self.table)

        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._refresh()

    def _refresh(self):
        watches = self.storage.get_watches()
        self.table.setRowCount(len(watches))
        for i, w in enumerate(watches):
            self.table.setItem(i, 0, QTableWidgetItem(w["keyword"]))
            self.table.setItem(i, 1, QTableWidgetItem(str(w["hits"])))
            ts = w["last_notified_at"]
            from datetime import datetime
            txt = datetime.fromtimestamp(ts).strftime("%m-%d %H:%M") if ts else "—"
            self.table.setItem(i, 2, QTableWidgetItem(txt))
            del_btn = QPushButton("删除")
            del_btn.clicked.connect(lambda _=False, kw=w["keyword"]: self._remove(kw))
            self.table.setCellWidget(i, 3, del_btn)

    def _add(self):
        kw = self.edit.text().strip()
        if kw and self.storage.add_watch(kw):
            self.edit.clear()
            self._refresh()

    def _remove(self, kw):
        self.storage.remove_watch(kw)
        self._refresh()
