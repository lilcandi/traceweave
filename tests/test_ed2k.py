"""eD2K 网络搜索客户端的离线测试。

fixtures 来自 2026-10 真实网络抓包：
- ed2k_results_sample.bin：eMule-Security 服务器对 "ubuntu" 的 300 条真实结果
  （解压后帧体），首条字段已被人工核对；
- server_met_sample.met：emule-security.org 官方 server.met（12 台服务器）。
"""
import struct
import zlib
from pathlib import Path
from unittest.mock import patch

from magent import ed2k

ROOT = Path(__file__).resolve().parent


# ---------- 搜索树构造 ----------

def test_build_query_single_term():
    """单词 = 一个词项节点 [0x01][2B长度][utf-8]。"""
    assert ed2k.build_query("ubuntu") == b"\x01\x06\x00" + b"ubuntu"


def test_build_query_multi_term_is_and_tree():
    """多词 = AND 树（服务器按"名称包含词"逐词匹配）。"""
    tree = ed2k.build_query("one piece")
    t1 = b"\x01\x03\x00one"
    t2 = b"\x01\x05\x00piece"
    assert tree == b"\x00\x00" + t1 + t2


def test_build_query_rejects_blank():
    try:
        ed2k.build_query("   ")
        assert False, "空查询应抛 ValueError"
    except ValueError:
        pass


# ---------- 标签解析 ----------

def test_parse_tag_compact_string():
    """新式紧凑字符串：类型 0x91 = 1 字节名 + 长度 1 的字符串（0x80|0x10+len）。"""
    (name, val), i = ed2k.parse_tag(b"\x91\x01" + b"A", 0)
    assert name == 0x01 and val == "A" and i == 3
    # 长度 9 的真实形态（服务器名 "ed2k-rust" 就这么存）
    (n2, v2), i2 = ed2k.parse_tag(b"\x99\x01" + b"123456789", 0)
    assert v2 == "123456789" and i2 == 11


def test_parse_tag_prefixed_string_and_u32():
    data = b"\x82\x01\x03\x00abc" + b"\x83\x02\x00\x01\x00\x00"
    (n1, v1), i = ed2k.parse_tag(data, 0)
    assert n1 == 1 and v1 == "abc"
    (n2, v2), i = ed2k.parse_tag(data, i)
    assert n2 == 2 and v2 == 256


def test_parse_tag_old_style():
    """旧式标签：2B 名长 + 名；字符串值带 2B 长度。"""
    data = b"\x02\x01\x00\x01\x05\x00hello"
    (name, val), i = ed2k.parse_tag(data, 0)
    assert name == 0x01 and val == "hello" and i == len(data)


def test_parse_tag_unknown_or_truncated_raises():
    import pytest
    with pytest.raises(ValueError):
        ed2k.parse_tag(b"\x99\x01", 0)  # 紧凑串声明 9 字节，实际只有 1 字节（截断）
    with pytest.raises(ValueError):
        ed2k.parse_tag(b"\x8c\x01\x00", 0)  # u32 声明但只有 1 字节


# ---------- 结果解析 ----------

def test_parse_real_result_sample():
    """真实抓包：300 条 ubuntu 结果，字段齐全。"""
    data = (ROOT / "ed2k_results_sample.bin").read_bytes()
    entries, has_more = ed2k.parse_search_results(data)
    assert len(entries) == 300
    assert has_more is False
    first = entries[0]
    assert len(first["hash"]) == 32  # 16 字节 MD4 的 hex
    assert first["hash"].startswith("89f2debb90c4")  # 已人工核对的首条
    assert "Ubuntu" in first["name"]
    assert first["size"] == 3374387
    assert first["sources"] == 9


def test_parse_zlib_compressed_payload():
    """大包整体 zlib 压缩（0x78 开头）要能自动解压。"""
    raw = (ROOT / "ed2k_results_sample.bin").read_bytes()
    entries, _ = ed2k.parse_search_results(zlib.compress(raw))
    assert len(entries) == 300


def test_parse_truncated_packet_never_raises():
    """截断包：解析多少算多少，绝不抛异常（网络健壮性契约）。"""
    data = (ROOT / "ed2k_results_sample.bin").read_bytes()[:200]
    entries, _ = ed2k.parse_search_results(data)
    assert isinstance(entries, list)
    assert ed2k.parse_search_results(b"") == ([], False)
    assert ed2k.parse_search_results(b"\x78\x01") == ([], False)  # 损坏的压缩流


# ---------- ed2k 链接 ----------

def test_ed2k_link_format():
    h = "0123456789abcdef0123456789abcdef"
    link = ed2k.ed2k_link("test file.mp4", 12345, h)
    assert link == "ed2k://|file|test%20file.mp4|12345|" + h.upper() + "|/"
    # 中文文件名要被正确编码
    link2 = ed2k.ed2k_link("海贼王.mkv", 1, "a" * 32)
    assert link2.startswith("ed2k://|file|%E6%B5%B7%E8%B4%BC%E7%8E%8B.mkv|1|")


# ---------- server.met 解析 ----------

def _sample_met_users(met: bytes) -> dict:
    """粗读 met 里的 users 数，供排序断言用。"""
    count = struct.unpack_from("<I", met, 1)[0]
    i, out = 5, {}
    for _ in range(count):
        ip_int = struct.unpack_from("<I", met, i)[0]; i += 4
        port = struct.unpack_from("<H", met, i)[0]; i += 2
        ntags = struct.unpack_from("<I", met, i)[0]; i += 4
        users = 0
        for _ in range(ntags):
            t = met[i]; i += 1
            nm, val = None, 0
            if 0x80 <= t <= 0x8F:
                nm = met[i:i + 1]; i += 1
                size = {0x80: 1, 0x81: 2, 0x82: 4, 0x83: 8}.get(t, 0)
                val = int.from_bytes(met[i:i + size], "little"); i += size
            else:
                nlen = struct.unpack_from("<H", met, i)[0]
                nm = met[i:i + nlen]; i += 2 + nlen
                if t == 0x02:
                    i += 2 + struct.unpack_from("<H", met, i)[0]
                elif t == 0x03:
                    val = struct.unpack_from("<I", met, i)[0]; i += 4
                elif t == 0x09:
                    val = met[i]; i += 1
                elif t == 0x0B:
                    val = struct.unpack_from("<Q", met, i)[0]; i += 8
            if nm == b"users":
                users = val
        ip = ".".join(str(b) for b in struct.pack("<I", ip_int))
        out[(ip, port)] = users
    return out


def test_parse_server_met_sample():
    """真实官方 server.met：10-12 台服务器，按用户数降序，过滤纯 IPv6。"""
    met = (ROOT / "server_met_sample.met").read_bytes()
    servers = ed2k._parse_server_met(met)
    assert 10 <= len(servers) <= 12
    assert all(ip.count(".") == 3 for ip, _ in servers)
    users = _sample_met_users(met)
    got = [users[(ip, port)] for ip, port in servers if (ip, port) in users]
    assert got == sorted(got, reverse=True), "必须按用户数降序"


def test_fetch_servers_uses_cache(tmp_path, monkeypatch):
    """缓存 1 小时内直接命中，不发起网络请求。"""
    cache = tmp_path / "ed2k_servers.json"
    cache.write_text('{"ts": %d, "servers": [{"ip": "1.2.3.4", "port": 4661}]}'
                     % (ed2k.time.time() + 100), encoding="utf-8")
    monkeypatch.setattr(ed2k, "SERVERS_CACHE", cache)

    def boom(*a, **k):
        raise AssertionError("不应发起网络请求")

    monkeypatch.setattr(ed2k.urllib.request, "urlopen", boom)
    assert ed2k.fetch_servers() == [("1.2.3.4", 4661)]


# ---------- 搜索聚合（打桩，不碰网络） ----------

def test_search_aggregates_and_dedupes():
    """多服务器结果按 hash 去重、来源数优先；无名坏条目丢弃。"""
    monkey_servers = [("1.1.1.1", 4661), ("2.2.2.2", 4661)]

    def fake_server_search(server, query, timeout, max_results, out, lock, names):
        if server[0] == "1.1.1.1":
            out.append({"hash": "a" * 32, "name": "x.iso", "size": 1,
                        "sources": 3, "complete": 1, "type": "", "server": "A"})
        else:
            out.append({"hash": "a" * 32, "name": "x.iso", "size": 1,
                        "sources": 9, "complete": 5, "type": "", "server": "B"})
            out.append({"hash": "b" * 32, "name": "", "size": 1,
                        "sources": 2, "complete": 0, "type": "", "server": "B"})

    with patch.object(ed2k, "fetch_servers", return_value=monkey_servers), \
         patch.object(ed2k, "_server_search", side_effect=fake_server_search), \
         patch.object(ed2k, "ThreadPoolExecutor", _InlinePool):
        rows = ed2k.search("x")

    assert len(rows) == 1
    assert rows[0]["server"] == "B" and rows[0]["sources"] == 9  # 来源多的胜出


class _InlinePool:
    """原地执行提交任务的假线程池。"""

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def submit(self, fn, *a, **k):
        fn(*a, **k)
        return _ImmediateFuture(lambda: None)


class _ImmediateFuture:
    """提交即原地执行的小桩，替掉线程池（测试不碰网络、不等待）。"""

    def __init__(self, fn, *a, **k):
        self._fn, self._a, self._k = fn, a, k

    def result(self, timeout=None):
        return self._fn(*self._a, **self._k)


def test_search_empty_query_returns_empty():
    assert ed2k.search("   ") == []
    assert ed2k.search("") == []


# ---------- UI 冒烟（不碰网络） ----------

def test_ed2k_window_sorting(qapp):
    """表头点击排序：数值列按底层值排（不是字典序），选中映射跟着行走。"""
    from PySide6.QtCore import Qt as _Qt

    from magent.ui.ed2k_window import Ed2kWindow

    w = Ed2kWindow()
    fake = [
        {"hash": "a" * 32, "name": "小文件", "size": 500, "type": "",
         "sources": 1, "complete": 0, "server": "S1"},
        {"hash": "b" * 32, "name": "中文件", "size": 1024 ** 3 * 2.5, "type": "",
         "sources": 9, "complete": 3, "server": "S2"},
        {"hash": "c" * 32, "name": "大文件", "size": 1024 ** 4 * 1.1, "type": "",
         "sources": 4, "complete": 1, "server": "S3"},
    ]
    w._token += 1
    w._on_done(w._token, fake, "")
    # 默认按可用源降序：9, 4, 1
    assert [w.table.item(r, 2).text() for r in range(3)] == ["9", "4", "1"]

    # 按大小升序：500B < 2.5GB < 1.1TB（字符串排序会得 "1.1TB"<"2.5GB"<"500B"）
    w.table.sortItems(1, _Qt.AscendingOrder)
    assert [w.table.item(r, 0).text() for r in range(3)] == ["小文件", "中文件", "大文件"]

    # 排序后选中第 2 行（显示"中文件"）必须还原到 hash b… 而不是按行号错取
    w.table.selectRow(1)
    assert w._selected()["hash"] == "b" * 32
    w.close()


def test_ed2k_window_renders_results(qapp):
    """窗口构造 + 结果渲染 + 选中行生成链接。"""
    from magent.ui.ed2k_window import Ed2kWindow

    w = Ed2kWindow()
    fake = [{"hash": "a" * 32, "name": "测试 资源.mkv", "size": 12345678,
             "type": "Video", "sources": 7, "complete": 2, "server": "x"}]
    w._token += 1                       # 模拟 do_search 发起的轮次
    w._on_done(w._token, fake, "")
    assert w.table.rowCount() == 1
    assert w._results[0]["name"] == "测试 资源.mkv"
    w.table.selectRow(0)
    assert "ed2k://|file|" in w.detail_lbl.text()
    # 过期轮次不渲染
    w._on_done(w._token + 99, fake, "")
    assert w.table.rowCount() == 1
    # 空结果文案
    w._on_done(w._token, [], "")
    assert "没有找到" in w.status.text()
    w.close()


# ---------- 大小范围约束（服务端过滤） ----------

def test_build_query_with_size_range():
    """min/max_size 编码为数值节点 [0x08][8B值][cmp][名长1][0x02]，多词 AND。"""
    GB = 1024 ** 3
    tree = ed2k.build_query("ubuntu", min_size=GB, max_size=4 * GB)
    term = b"\x01\x06\x00ubuntu"
    ge = ed2k.node_size(GB, ed2k.CMP_GE)
    le = ed2k.node_size(4 * GB, ed2k.CMP_LE)
    assert tree == (b"\x00\x00" + (b"\x00\x00" + term + ge) + le)
    # 数值节点字节形态核对
    assert ge[0] == 0x08 and struct.unpack_from("<Q", ge, 1)[0] == GB
    assert ge[9] == ed2k.CMP_GE and ge[10:12] == b"\x01\x00" and ge[12] == 0x02


def test_build_query_size_only_uses_wildcard():
    """无关键词纯大小搜索：用 eMule 语义的通配词 "*" 匹配全部文件名。"""
    tree = ed2k.build_query("", min_size=500 * 1024 ** 2)
    assert b"\x01\x01\x00*" in tree  # 通配词在树里
    assert tree.endswith(ed2k.node_size(500 * 1024 ** 2, ed2k.CMP_GE))


def test_search_passes_size_to_query_builder():
    """search() 的 min/max_size 必须进搜索树。"""
    captured = {}

    def fake_server_search(server, tree, timeout, max_results, out, lock, names):
        captured["tree"] = tree

    with patch.object(ed2k, "fetch_servers", return_value=[("1.1.1.1", 4661)]), \
         patch.object(ed2k, "_server_search", side_effect=fake_server_search), \
         patch.object(ed2k, "ThreadPoolExecutor", _InlinePool):
        ed2k.search("ubuntu", min_size=1024, max_size=2048)
    assert captured["tree"] == ed2k.build_query("ubuntu", min_size=1024, max_size=2048)


def test_ed2k_window_passes_filters(qapp, monkeypatch):
    """窗口的大小/数量选择要原样传给 ed2k.search。"""
    from magent.ui import ed2k_window as ew
    from magent.ui.ed2k_window import Ed2kWindow

    captured = {}

    def fake_search(q, timeout=15.0, max_results=400, **kw):
        captured.update({"q": q, "max_results": max_results, **kw})
        return []

    monkeypatch.setattr(ew.ed2k, "search", fake_search)
    w = Ed2kWindow()
    w.qedit.setText("ubuntu")
    w.min_size_box.setCurrentIndex(3)   # ≥1GB
    w.max_size_box.setCurrentIndex(0)   # 不限
    w.count_box.setCurrentIndex(2)      # 500
    w._search_task(w._token + 1, "ubuntu",
                   w.min_size_box.currentData(), w.max_size_box.currentData(),
                   w.count_box.currentData())
    assert captured == {"q": "ubuntu", "max_results": 500,
                        "min_size": 1024 ** 3, "max_size": 0}
    # 下限>上限：不发搜索，直接提示
    w.min_size_box.setCurrentIndex(6)   # ≥10GB
    w.max_size_box.setCurrentIndex(2)   # ≤1GB
    w.do_search()
    assert "无效" in w.status.text()
    w.close()


# ---------- 外部客户端探测与转交（v2.0 第二阶段） ----------

def test_has_ed2k_handler_non_windows_defaults_true(monkeypatch):
    """非 Windows 没有低成本的通用探测方式，保守返回 True。"""
    monkeypatch.setattr(ed2k.sys, "platform", "linux")
    assert ed2k.has_ed2k_handler() is True


class _FakeKeyCtx:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_has_ed2k_handler_windows_installed(monkeypatch):
    """Windows 下 HKCR\\ed2k\\shell\\open\\command 存在即判定已关联。"""
    import sys as _sys
    import types as _types

    monkeypatch.setattr(ed2k.sys, "platform", "win32")

    def _open_key(root, path):
        if root == "HKCR" and path == r"ed2k\shell\open\command":
            return _FakeKeyCtx()
        raise OSError("not found")

    fake_winreg = _types.SimpleNamespace(
        HKEY_CLASSES_ROOT="HKCR", HKEY_CURRENT_USER="HKCU", OpenKey=_open_key)
    monkeypatch.setitem(_sys.modules, "winreg", fake_winreg)
    assert ed2k.has_ed2k_handler() is True


def test_has_ed2k_handler_windows_not_installed(monkeypatch):
    """两个注册表位置都探测不到时返回 False（而不是抛异常）。"""
    import sys as _sys
    import types as _types

    monkeypatch.setattr(ed2k.sys, "platform", "win32")

    def _open_key(root, path):
        raise OSError("not found")

    fake_winreg = _types.SimpleNamespace(
        HKEY_CLASSES_ROOT="HKCR", HKEY_CURRENT_USER="HKCU", OpenKey=_open_key)
    monkeypatch.setitem(_sys.modules, "winreg", fake_winreg)
    assert ed2k.has_ed2k_handler() is False


def test_open_selected_external_prompts_when_no_handler(qapp, monkeypatch):
    """未检测到客户端时给出友好提示，而不是直接尝试打开或报错崩溃。"""
    from magent.ui import ed2k_window as ew
    from magent.ui.ed2k_window import Ed2kWindow

    w = Ed2kWindow()
    fake = [{"hash": "a" * 32, "name": "测试.mkv", "size": 123,
             "type": "", "sources": 1, "complete": 0, "server": "s"}]
    w._token += 1
    w._on_done(w._token, fake, "")
    w.table.selectRow(0)

    monkeypatch.setattr(ew.ed2k, "has_ed2k_handler", lambda: False)
    shown = {}
    monkeypatch.setattr(
        ew.QMessageBox, "information",
        lambda *a, **k: shown.setdefault("called", True))
    opened = {}
    monkeypatch.setattr(
        ew.os, "startfile",
        lambda *a, **k: opened.setdefault("called", True))
    w._open_selected_external()
    assert shown.get("called") is True
    assert "called" not in opened   # 没有客户端就不该尝试打开
    w.close()


def test_open_selected_external_opens_when_handler_present(qapp, monkeypatch):
    """检测到客户端时转交 ed2k:// 链接给系统默认处理方式。"""
    from magent.ui import ed2k_window as ew
    from magent.ui.ed2k_window import Ed2kWindow

    w = Ed2kWindow()
    fake = [{"hash": "b" * 32, "name": "测试2.mkv", "size": 456,
             "type": "", "sources": 2, "complete": 1, "server": "s"}]
    w._token += 1
    w._on_done(w._token, fake, "")
    w.table.selectRow(0)

    monkeypatch.setattr(ew.ed2k, "has_ed2k_handler", lambda: True)
    monkeypatch.setattr(ew.sys, "platform", "win32")
    opened = {}

    def fake_startfile(link):
        opened["link"] = link
    monkeypatch.setattr(ew.os, "startfile", fake_startfile)
    w._open_selected_external()
    assert "ed2k://|file|" in opened["link"]
    assert "已交给 eMule/aMule 打开" in w.status.text()
    w.close()


def test_open_selected_external_no_selection_shows_hint(qapp):
    from magent.ui.ed2k_window import Ed2kWindow

    w = Ed2kWindow()
    w._open_selected_external()
    assert "先选中" in w.status.text()
    w.close()
