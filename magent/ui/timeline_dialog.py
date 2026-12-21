"""搜索历史时间线（v3.0 阶段4 P1）：按日期分组的伪时间线。

用 QListWidget 分组而非 QtCharts，避免新增依赖（见 RESEARCH_v3_ui_features.md）。
"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout,
)


class TimelineDialog(QDialog):
    """按日期倒序展示搜索历史，支持关键词过滤；双击可回填查询。"""

    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.setWindowTitle("🕐 搜索时间线")
        self.resize(520, 560)
        self.storage = storage
        v = QVBoxLayout(self)
        self.filter_edit = QLineEdit(placeholderText="按关键词过滤历史…")
        self.filter_edit.textChanged.connect(self._refresh)
        v.addWidget(self.filter_edit)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self._on_double)
        v.addWidget(self.list, 1)
        self._refresh()

    def _refresh(self) -> None:
        self.list.clear()
        needle = self.filter_edit.text().strip().lower()
        rows = self.storage.get_history(500)
        groups: dict[str, list] = {}
        for r in rows:
            q = r["query"]
            if needle and needle not in q.lower():
                continue
            day = datetime.fromtimestamp(r["ts"]).strftime("%Y-%m-%d")
            groups.setdefault(day, []).append(q)
        for day in sorted(groups, reverse=True):
            head = QListWidgetItem(f"📅 {day}（{len(groups[day])} 次）")
            head.setFlags(Qt.NoItemFlags)
            font = head.font()
            font.setBold(True)
            head.setFont(font)
            self.list.addItem(head)
            for q in groups[day]:
                self.list.addItem(QListWidgetItem(f"    🕐 {q}"))

    def _on_double(self, item: QListWidgetItem) -> None:
        text = item.text().strip()
        if text.startswith("🕐"):
            self.selected_query = text[1:].strip()
            self.accept()
