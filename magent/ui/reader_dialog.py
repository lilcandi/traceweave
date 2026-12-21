"""网页正文抓取与离线阅读对话框（v3.0 阶段4 P1）。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser,
    QVBoxLayout,
)

from .. import articles


class ReaderDialog(QDialog):
    """输入/接收一个 URL → 抓正文 → 阅读 → 保存离线。网络抓取在子线程。"""

    fetched = Signal(object)   # dict | None

    def __init__(self, storage, url: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("📖 网页阅读器 — 抓取正文并离线保存")
        self.resize(720, 560)
        self.storage = storage
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reader")
        self._current_url = ""
        self.fetched.connect(self._on_fetched)

        v = QVBoxLayout(self)
        row = QHBoxLayout()
        self.url_edit = QLineEdit(url, placeholderText="粘贴网页 URL，如 https://example.com/article")
        self.url_edit.returnPressed.connect(self.fetch)
        self.go_btn = QPushButton("抓取正文")
        self.go_btn.clicked.connect(self.fetch)
        self.save_btn = QPushButton("💾 保存离线")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self._save)
        row.addWidget(self.url_edit, 1)
        row.addWidget(self.go_btn)
        row.addWidget(self.save_btn)
        v.addLayout(row)

        self.status = QLabel("输入 URL 后点「抓取正文」")
        v.addWidget(self.status)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        v.addWidget(self.view, 1)

        if url:
            self.fetch()

    def fetch(self):
        url = self.url_edit.text().strip()
        if not url:
            return
        from ..compliance import check_scope
        ok, reason = check_scope(url)
        if not ok:
            self.status.setText("⚠ " + reason)
            return
        self._current_url = url
        self.status.setText("抓取中…")
        self.go_btn.setEnabled(False)
        self.save_btn.setEnabled(False)
        self._pool.submit(self._task, url)

    def _task(self, url: str):
        self.fetched.emit(articles.fetch_article(url))

    def _on_fetched(self, art):
        self.go_btn.setEnabled(True)
        if not art:
            self.status.setText("⚠ 抓取失败或页面正文太少（可能需登录/被墙/非 HTML）")
            return
        self.status.setText(f"✅ 已抓取：{art['title'][:60]}")
        self.view.setPlainText(art["text"])
        self._art = art
        self.save_btn.setEnabled(True)

    def _save(self):
        art = getattr(self, "_art", None)
        if not art:
            return
        self.storage.save_article(art)
        self.status.setText(f"💾 已保存离线：{art['title'][:50]}")

    def closeEvent(self, event):
        self._pool.shutdown(wait=False, cancel_futures=True)
        event.accept()
