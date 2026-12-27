"""自动代理探测与 need_proxy 源代理注入的回归测试。"""
import magent.proxy_detect as pd
from magent.sources import base


def test_detect_proxy_reads_windows_system_proxy(monkeypatch):
    """Windows 系统代理设置应被探测到。"""
    monkeypatch.setattr(pd, "_windows_system_proxy", lambda: "http://127.0.0.1:18080")
    monkeypatch.setattr(pd, "_env_proxy", lambda: "")
    monkeypatch.setattr(pd, "_scan_local_ports", lambda: "")
    assert pd.detect_proxy() == "http://127.0.0.1:18080"


def test_detect_proxy_falls_back_to_ports(monkeypatch):
    monkeypatch.setattr(pd, "_windows_system_proxy", lambda: "")
    monkeypatch.setattr(pd, "_env_proxy", lambda: "")
    monkeypatch.setattr(pd, "_scan_local_ports", lambda: "http://127.0.0.1:7890")
    assert pd.detect_proxy() == "http://127.0.0.1:7890"


def test_detect_proxy_returns_empty_when_none(monkeypatch):
    monkeypatch.setattr(pd, "_windows_system_proxy", lambda: "")
    monkeypatch.setattr(pd, "_env_proxy", lambda: "")
    monkeypatch.setattr(pd, "_scan_local_ports", lambda: "")
    assert pd.detect_proxy() == ""


def test_thread_auto_proxy_is_isolated():
    """线程本地自动代理互不污染。"""
    base._set_thread_auto_proxy("http://127.0.0.1:18080")
    assert base._get_thread_auto_proxy() == "http://127.0.0.1:18080"
    base._set_thread_auto_proxy("")
    assert base._get_thread_auto_proxy() == ""
