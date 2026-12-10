"""死代理自动降级直连的离线测试。

真实场景：设置里配置了代理但代理软件没开（Clash 已退出）→
所有源在死代理上连接被拒 → 全部 0 结果。修复后全局请求路径会先
TCP 探测代理端口，判死即降级直连；健康检查的显式代理探测不降级。
"""
import urllib.request

from magent.sources import base


class _FakeResp:
    def __init__(self):
        self.headers = {}

    def read(self):
        return b"ok"

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _FakeOpener:
    def __init__(self, tag):
        self.tag = tag

    def open(self, req, timeout=10):
        self.opened_with = req
        return _FakeResp()


def _with_fake_openers(monkeypatch):
    """劫持 _opener_for，记录每次取的是哪种 opener（代理/直连）。"""
    taken = []
    openers = {}

    def fake_opener_for(proxy):
        if proxy not in openers:
            openers[proxy] = _FakeOpener(proxy)
        taken.append(proxy)
        return openers[proxy]

    monkeypatch.setattr(base, "_opener_for", fake_opener_for)
    monkeypatch.setattr(base, "_proxy_alive_cache", {})
    return taken, openers


def test_dead_proxy_falls_back_to_direct(monkeypatch):
    """全局代理判死 → 该请求必须降级走直连 opener，并留下降级标记。"""
    taken, openers = _with_fake_openers(monkeypatch)
    monkeypatch.setattr(base, "_proxy_ok", lambda p: False)

    base.set_proxy("http://127.0.0.1:1")  # 死端口
    data = base.SearchSource.http_get_bytes("http://example.com/x", 5)
    assert data == b"ok"
    assert taken and taken[-1] == "", "判死后应取直连 opener"
    assert base.proxy_fallback_active == "http://127.0.0.1:1"


def test_alive_proxy_used_when_listening(monkeypatch):
    """代理存活时正常走代理 opener，不留降级标记。"""
    taken, openers = _with_fake_openers(monkeypatch)
    monkeypatch.setattr(base, "_proxy_ok", lambda p: True)

    base.set_proxy("http://127.0.0.1:7897")
    base.SearchSource.http_get_bytes("http://example.com/x", 5)
    assert taken and taken[-1] == "http://127.0.0.1:7897"
    assert base.proxy_fallback_active is None


def test_explicit_proxy_never_falls_back(monkeypatch):
    """健康检查的显式代理探测必须如实反映，不可降级（否则谎报代理可用）。"""
    taken, openers = _with_fake_openers(monkeypatch)
    monkeypatch.setattr(base, "_proxy_ok", lambda p: False)

    base.SearchSource.http_get_bytes("http://example.com/x", 5,
                                     proxy="http://127.0.0.1:1")
    assert taken and taken[-1] == "http://127.0.0.1:1", "显式代理被降级了"


def test_no_proxy_configured_goes_direct(monkeypatch):
    """未配置代理：直连 opener，不发起任何 TCP 探测。"""
    taken, openers = _with_fake_openers(monkeypatch)
    called = []
    monkeypatch.setattr(base, "_proxy_ok", lambda p: called.append(p))

    base.set_proxy("")
    base.SearchSource.http_get_bytes("http://example.com/x", 5)
    assert taken and taken[-1] == ""
    assert not called, "无代理时不该探测代理端口"


def test_proxy_alive_probe_real_socket():
    """真实 TCP 探测：本机随机关闭端口判死，监听端口判活。"""
    import socket

    base._proxy_alive_cache.clear()
    assert base._proxy_ok("http://127.0.0.1:9") is False  # discard 端口通常关闭

    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    try:
        base._proxy_alive_cache.clear()
        assert base._proxy_ok(f"http://127.0.0.1:{port}") is True
    finally:
        srv.close()
