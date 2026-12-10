"""pytest 共享夹具：QApplication（无头）与离线性守卫。"""
from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp():
    """整个测试会话共用一个 QApplication（Qt 只允许存在一个）。"""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    yield app


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    """主窗口关闭时会保存界面状态：测试里重定向到临时目录，不污染用户 config.json。"""
    from magent import config
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")


@pytest.fixture(autouse=True)
def _no_headless(monkeypatch):
    """MainWindow 会按默认配置打开无头浏览器开关；之后的源测试会真的拉起 Playwright 卡死。"""
    from magent import sources
    monkeypatch.setitem(sources.RUNTIME, "headless", False)
