"""单源硬超时（watchdog）回归测试。

真实场景（2026-12 接手复测）：被黑洞/多镜像的源会让一次 search 远超
`web_timeout` —— btsow 单源实测 60s+ 才返回，UI 一直显示「搜索中 源 n/11」。
urllib 的 timeout 只覆盖 socket 读写，DNS 与镜像轮换不受约束，所以必须在
调用侧加一道硬超时：到点就放弃、按失败熔断，不能等它自然结束。
"""
from __future__ import annotations

import time

import pytest

from magent.sources.base import SearchSource
from magent.ui import main_window as mw


def test_call_bounded_returns_value():
    assert mw._call_bounded(lambda: 42, 2.0) == 42


def test_call_bounded_propagates_exception():
    def boom():
        raise ValueError("适配器炸了")

    with pytest.raises(ValueError, match="适配器炸了"):
        mw._call_bounded(boom, 2.0)


def test_call_bounded_abandons_hung_call():
    t0 = time.monotonic()
    with pytest.raises(TimeoutError):
        mw._call_bounded(lambda: time.sleep(3.0), 0.2)
    assert time.monotonic() - t0 < 1.5, "硬超时没有及时放弃等待"


class _HangingSource(SearchSource):
    id = "hang"
    name = "挂起源"
    probe_url = "https://example.invalid/"
    probe_marker = "OK"

    def search(self, query: str, timeout: float = 12.0) -> list:
        time.sleep(3.0)          # 模拟黑洞站点：远慢于 web_timeout
        return []


def test_ui_search_marks_hard_timeout_as_failure(qapp, monkeypatch):
    """超时也要经信号回 UI（显示失败源），并进入冷却，不能卡住整轮搜索。"""
    monkeypatch.setattr(mw, "SRC_HARD_GRACE", 0.1)
    w = mw.MainWindow()
    try:
        w.cfg["web_timeout"] = 0.2
        got: list = []
        w.search_done.connect(lambda *a: got.append(a))
        t0 = time.monotonic()
        w._web_search(1, _HangingSource(), "whatever")
        elapsed = time.monotonic() - t0

        assert elapsed < 1.5, f"UI 侧被慢源拖住了 {elapsed:.1f}s"
        assert got, "超时后没有向 UI 发结果信号"
        assert "TimeoutError" in got[0][3], got[0]
        assert w._src_cooldown.get("hang", 0) > 0, "超时源没有进入冷却"
    finally:
        w.close()


def test_budget_defaults_and_source_override(qapp):
    """默认 = web_timeout + 10；慢源可声明自己的预算（heimabo=45）。"""

    class _Slow(SearchSource):
        id = "slow"
        name = "慢源"
        probe_url = "https://example.invalid/"
        search_budget = 45.0

    w = mw.MainWindow()
    try:
        w.cfg["web_timeout"] = 12
        assert w._budget_for(_HangingSource()) == 12 + mw.SRC_HARD_GRACE
        assert w._budget_for(_Slow()) == 45.0
        w.cfg["web_timeout"] = 5
        assert w._budget_for(_Slow()) == 45.0, "自定义预算不应随 web_timeout 变"
    finally:
        w.close()
