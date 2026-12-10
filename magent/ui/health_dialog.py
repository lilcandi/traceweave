"""源健康检查对话框：并发探测内置源 + 候选站点，实时刷新表格。"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from .. import config, health, sources

_COLS = ["源 / 站点", "状态", "延迟", "详情"]
_STATE_LABEL = {health.STATE_OK: "✅ 直连可用",
                health.STATE_PROXY: "⚠ 需代理",
                health.STATE_FAIL: "❌ 不通"}


class HealthDialog(QDialog):
    row_done = Signal(int, int, str, str)  # 代次, row, 状态, 详情

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("源健康检查")
        self.resize(760, 460)
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="health")
        self._gen = 0  # 代次：重新检测后，旧一轮在途结果按代次丢弃
        self.row_done.connect(self._on_row_done)

        v = QVBoxLayout(self)
        tip = QLabel("并发探测所有搜索源与候选站点：先试直连，直连不通再试设置里的代理，"
                     "据此区分「直连可用 / 需代理 / 不通」。\n"
                     "被 WAF/JS 门禁拦住的站点，可在主界面底部源状态栏点色点，用真实浏览器打开。")
        tip.setWordWrap(True)
        v.addWidget(tip)

        self.table = QTableWidget(0, len(_COLS))
        self.table.setHorizontalHeaderLabels(_COLS)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        v.addWidget(self.table, 1)

        bar = QHBoxLayout()
        self.refresh_btn = QPushButton("重新检测")
        self.refresh_btn.clicked.connect(self.start)
        bar.addStretch(1)
        bar.addWidget(self.refresh_btn)
        v.addLayout(bar)

        self.start()

    def start(self) -> None:
        self._gen += 1
        gen = self._gen
        self._proxy = config.load().get("proxy", "")   # 一次读取，避免每行重复读盘
        rows = [(s.name, "内置源", s) for s in sources.SOURCES]
        rows += [(name, "候选监控", None) for name, url in health.EXTRA_CANDIDATES]
        self.table.setRowCount(len(rows))
        for i, (name, kind, _src) in enumerate(rows):
            for col, val in ((0, name), (1, "…检测中"), (2, "—"), (3, kind)):
                it = QTableWidgetItem(val)
                if col == 1:
                    it.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(i, col, it)
        for i, (name, _kind, src) in enumerate(rows):
            self._pool.submit(self._probe_row, gen, i, src, name)

    def _probe_row(self, gen: int, row: int, src, name: str) -> None:
        try:
            if src is not None:
                # 三态判定与底部状态栏保持同一套逻辑（直连优先，失败再试代理）
                state, detail = health.check_source(
                    src, proxy=self._proxy, timeout=6.0)
                status = _STATE_LABEL.get(state, state)
            else:
                _, _, status, detail = health.probe_extra(
                    name, dict(health.EXTRA_CANDIDATES)[name])
        except Exception as e:  # 探测自身异常也如实上报，不让该行停在"检测中"
            status, detail = "❌ 异常", f"{type(e).__name__}: {e}"
        self.row_done.emit(gen, row, status, detail)

    def _on_row_done(self, gen: int, row: int, status: str, detail: str) -> None:
        if gen != self._gen:  # 上一轮的迟到结果，不能覆盖新一轮
            return
        if row >= self.table.rowCount():
            return
        self.table.setItem(row, 1, QTableWidgetItem(status))
        m = re.search(r"(\d+)\s*ms", detail)
        self.table.setItem(row, 2, QTableWidgetItem(f"{m.group(1)}ms" if m else "—"))
        for col in range(4):
            it = self.table.item(row, col)
            if it:
                it.setToolTip(detail)

    def closeEvent(self, event) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
        event.accept()
