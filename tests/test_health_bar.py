"""底部源状态栏（绿/黄/红）与连通性判定的回归测试。

需求（2026-09-16）：
- 源健康检查**启动时默认开启**，不再是底部按钮；
- 底部常驻状态栏：直连通过=绿、需代理=黄、不通=红；
- 有「重试」按钮；点色点直接打开该网站。

真实环境注意：代理端口没开时，"需代理"的源应当报红并说明原因
（而不是让人误以为站点坏了）。
"""
from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import patch

from magent import health
from magent.sources.base import SearchSource
from magent.sources import SOURCES

ROOT = Path(__file__).resolve().parent.parent


def _src(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


# ---------- 三态判定 ----------

class _FakeSource(SearchSource):
    id = "fake"
    name = "假源"
    probe_url = "https://example.invalid/"
    probe_marker = "OK"

    def __init__(self, behaviors):
        # behaviors: {proxy: (ok, status, detail)}；proxy 为 "" 表示直连
        self.behaviors = behaviors
        self.calls = []

    def probe(self, timeout=10.0, proxy=None):
        self.calls.append(proxy)
        return self.behaviors.get(proxy, (False, "❌ 不可达", "URLError"))


def test_direct_ok_is_green():
    s = _FakeSource({"": (True, "✅ 可用", "100ms")})
    state, detail = health.check_source(s, proxy="")
    assert state == health.STATE_OK
    assert "直连" in detail
    assert s.calls == [""], "直连成功就不该再去试代理"


def test_needs_proxy_is_yellow():
    s = _FakeSource({"": (False, "❌ 不可达", "URLError"),
                     "http://127.0.0.1:9": (True, "✅ 可用", "800ms")})
    with patch.object(health, "proxy_alive", return_value=True):
        state, detail = health.check_source(s, proxy="http://127.0.0.1:9")
    assert state == health.STATE_PROXY, detail
    assert "需代理" in detail


def test_unreachable_is_red():
    s = _FakeSource({"": (False, "❌ 不可达", "URLError"),
                     "http://127.0.0.1:9": (False, "❌ 不可达", "URLError")})
    with patch.object(health, "proxy_alive", return_value=True):
        state, _ = health.check_source(s, proxy="http://127.0.0.1:9")
    assert state == health.STATE_FAIL


def test_no_proxy_configured_mentions_it():
    s = _FakeSource({"": (False, "❌ 不可达", "URLError")})
    state, detail = health.check_source(s, proxy="")
    assert state == health.STATE_FAIL
    assert "未配置代理" in detail


def test_dead_proxy_port_is_reported_not_silently_red():
    """代理端口没监听时必须说明原因 —— 否则用户以为站点坏了。

    真实场景：Clash 未启动时 Nyaa/动漫花园 必然红，提示里要指出是代理没开。
    """
    s = _FakeSource({"": (False, "❌ 不可达", "URLError")})
    with patch.object(health, "proxy_alive", return_value=False):
        state, detail = health.check_source(s, proxy="http://127.0.0.1:7897")
    assert state == health.STATE_FAIL
    assert "代理未运行" in detail
    # 代理不可用时不应再去逐个源空试代理（省时间）
    assert s.calls == [""], s.calls


def test_proxy_alive_detects_closed_port():
    """真实探测：连一个几乎不可能监听的端口应当是 False。"""
    assert health.proxy_alive("http://127.0.0.1:9", timeout=0.4) is False
    assert health.proxy_alive("", timeout=0.4) is False


# ---------- 代理按次指定（不改全局状态） ----------

class _RealProbeSource(SearchSource):
    """不重写 probe 的源 —— 用于验证基类 probe 的真实行为。"""

    id = "realprobe"
    name = "真探测"
    probe_url = "https://example.invalid/"
    probe_marker = "OK"


def test_probe_accepts_explicit_proxy_without_touching_global():
    """健康检查必须能"另一个代理"探测而**不影响全局代理**。

    早期实现只能改全局 set_proxy()，会在用户搜索时把代理改掉。
    """
    import inspect
    from magent.sources import base as basemod
    assert "proxy" in inspect.signature(SearchSource.probe).parameters, \
        "probe 不支持显式代理"
    assert "proxy" in inspect.signature(SearchSource.http_get_bytes).parameters, \
        "http_get_bytes 不支持显式代理"

    before = basemod._PROXY
    with patch.object(SearchSource, "_http_get",
                      return_value="<html>OK</html>") as m:
        ok, status, _detail = _RealProbeSource().probe(
            2.0, proxy="http://127.0.0.1:9")
    assert ok and "✅" in status, status
    assert m.call_args is not None, "probe 未发起请求"
    assert m.call_args.kwargs.get("proxy") == "http://127.0.0.1:9", m.call_args
    assert basemod._PROXY == before, "探测改动了全局代理状态"


def test_proxy_openers_are_built_per_proxy():
    """按次指定的代理要真的进 opener；空串则不得带任何代理。

    注：`ProxyHandler({})` 不注册任何 *_open 方法（空字典没有条目）——
    这正是"强制直连"的机制：build_opener 会跳过默认 ProxyHandler，
    从而忽略 HTTP_PROXY 等环境变量。
    """
    import urllib.request
    from magent.sources import base as basemod

    forced_direct = basemod._opener_for("")
    assert all(not h.proxies for h in forced_direct.handlers
               if isinstance(h, urllib.request.ProxyHandler)), \
        "强制直连的 opener 里混入了代理配置"

    with_proxy = basemod._opener_for("http://127.0.0.1:9")
    ph = [h for h in with_proxy.handlers
          if isinstance(h, urllib.request.ProxyHandler)]
    assert ph, "显式代理未注册进 opener"
    assert ph[0].proxies.get("http") == "http://127.0.0.1:9", ph[0].proxies

    # 缓存：同一代理串应复用同一个 opener 对象
    assert basemod._opener_for("http://127.0.0.1:9") is with_proxy


# ---------- UI: 状态栏取代按钮 ----------

def test_health_row_replaces_buttons():
    src = _src("magent/ui/main_window.py")
    assert "def _build_health_row" in src, "缺少底部源状态栏"
    assert "self.health_chips" in src, "缺少每个源的色点"
    assert "health_retry" in src, "缺少重试按钮"
    assert "源健康检查" not in src, "旧的「源健康检查」按钮未移除"
    assert "所有网站" not in src, "旧的「所有网站」按钮未移除"


def test_health_check_runs_on_startup_by_default():
    src = _src("magent/ui/main_window.py")
    assert "health_check_on_startup" in src, "启动检测开关未接线"
    from magent import config
    assert config.DEFAULTS.get("health_check_on_startup") is True, \
        "启动检测默认应为开启"


def test_chip_click_opens_site_with_keyword():
    """点色点要能直通网站；有关键词时带上该关键词搜索。"""
    src = _src("magent/ui/main_window.py")
    tree = ast.parse(src)
    fn = next((n for n in ast.walk(tree)
               if isinstance(n, ast.FunctionDef) and n.name == "_open_source"), None)
    assert fn is not None, "缺少 _open_source（点击色点直通网站）"
    body = ast.get_source_segment(src, fn) or ""
    assert "SEARCH_URLS" in body, "未使用各站搜索 URL 模板"
    assert "openUrl" in body, "未调用浏览器打开"
    assert health.SEARCH_URLS, "SEARCH_URLS 为空"
    assert all("{q}" in v for v in health.SEARCH_URLS.values()), \
        "搜索模板缺少 {q} 占位符"


def test_every_builtin_source_has_search_url_or_site_url():
    """每个内置源都要能"点开"——至少要有 site_url 兜底。"""
    for s in SOURCES:
        assert getattr(s, "site_url", ""), f"{s.id} 缺 site_url"
