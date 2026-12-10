"""全量饱和搜索选项面板：选择大小/时间/结果数量后一键开始。

点击「🚀 开始全量饱和搜索」后 accept()，由主窗口读取 values() 启动
Ultra 饱和流程（并发全部源 → 自动深翻分页 → 直到上限或饱和）。
"""
from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QSpinBox, QVBoxLayout,
)

_SIZE_PRESETS = (
    ("大小: 不限", 0, None),
    ("< 1GB", 0, 1),
    ("1-10GB", 1, 10),
    ("10-20GB", 10, 20),
    ("20-40GB", 20, 40),
    ("40GB+", 40, None),
)
_TIME_PRESETS = (
    ("时间: 不限", 0),
    ("24小时内", 86400),
    ("7天内", 7 * 86400),
    ("30天内", 30 * 86400),
    ("90天内", 90 * 86400),
    ("一年内", 365 * 86400),
)


class UltraDialog(QDialog):
    def __init__(self, query: str, size_range=(0, None), time_secs: int = 0,
                 limit: int = 200, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ultra 全域饱和搜索")
        self.resize(470, 10)

        v = QVBoxLayout(self)
        self.qedit = QLineEdit(query or "",
                               placeholderText="独立的饱和搜索框：输入番号/关键词…")
        self.qedit.setMinimumHeight(34)
        f = QFont()
        f.setPointSize(11)
        f.setBold(True)
        self.qedit.setFont(f)
        v.addWidget(QLabel("⚡ 饱和搜索关键词"))
        v.addWidget(self.qedit)
        tip = QLabel("并发全部搜索源，并自动深翻支持分页的站点（饱和式抓取），\n"
                     "按下方条件过滤后聚合展示。耗时较长，请耐心等待。")
        tip.setWordWrap(True)
        v.addWidget(tip)

        form = QFormLayout()
        self.size_box = QComboBox()
        for label, lo, hi in _SIZE_PRESETS:
            self.size_box.addItem(label, (lo, hi))
        for i in range(self.size_box.count()):
            if self.size_box.itemData(i) == tuple(size_range):
                self.size_box.setCurrentIndex(i)
                break
        form.addRow("文件大小", self.size_box)

        self.time_box = QComboBox()
        for label, secs in _TIME_PRESETS:
            self.time_box.addItem(label, secs)
        for i in range(self.time_box.count()):
            if int(self.time_box.itemData(i)) == int(time_secs):
                self.time_box.setCurrentIndex(i)
                break
        form.addRow("时间范围", self.time_box)

        self.limit_spin = QSpinBox()
        self.limit_spin.setRange(50, 1999)
        self.limit_spin.setValue(int(limit))
        self.limit_spin.setSingleStep(50)
        self.limit_spin.setSuffix(" 条")
        form.addRow("结果数量上限", self.limit_spin)
        v.addLayout(form)

        bar = QHBoxLayout()
        bar.addStretch(1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        start = QPushButton("🚀 开始全量饱和搜索")
        start.setObjectName("primaryBtn")
        start.setDefault(True)
        start.clicked.connect(self.accept)
        bar.addWidget(cancel)
        bar.addWidget(start)
        v.addLayout(bar)

    # ---- 供主窗口读取的选择结果 ----

    def size_range(self) -> tuple:
        return self.size_box.currentData()

    def time_secs(self) -> int:
        return int(self.time_box.currentData())

    def limit(self) -> int:
        return self.limit_spin.value()

    def keyword(self) -> str:
        return self.qedit.text().strip()

