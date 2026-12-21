import base64
import json
from unittest.mock import patch

import pytest

from magent.sources.apibay import ApibaySource
from magent.sources.base import SearchResult, extract_infohash, parse_size
from magent.sources.btsow import BtsowSource, extract_domains
from magent.sources.protected_sites import HeimaciliSource
from magent.sources.rotating import parse_result_links

APIBAY_ROWS = [
    {"name": "The.Wandering.Earth.2019.1080p.WEBRip", "info_hash": "E2FCE9CAF865FCF288284DCABC914021EE0DD23C",
     "seeders": "46", "size": "1460960454", "added": "1556655442"},
    {"name": "流浪地球 1080p BD国语中字", "info_hash": "B" * 40,
     "seeders": "12", "size": "3543000000", "added": "1690000000"},
    {"name": "Ubuntu.24.04.LTS.amd64", "info_hash": "C" * 40,
     "seeders": "9", "size": "100", "added": "1700000000"},
]


def test_parse_size():
    assert parse_size("3.3GB") == int(3.3 * 1024**3)
    assert parse_size("720 MiB") == 720 * 1024**2
    assert parse_size("15 kB") == 15 * 1024
    assert parse_size("无体积") == 0
    assert parse_size("") == 0


def test_extract_infohash():
    ih = "0123456789abcdef0123456789abcdef01234567"
    assert extract_infohash(f"/hash/{ih}") == ih
    assert extract_infohash(f"/hash/{ih}ff") is None  # 嵌在更长 hex 串里不算 hash
    assert extract_infohash("no hash here") is None


def test_apibay_mapping_and_relevance():
    s = ApibaySource()
    with patch.object(s, "_http_get", return_value=json.dumps(APIBAY_ROWS)):
        out = s.search("wandering earth")
    assert len(out) == 1  # ubuntu 行被相关性过滤
    r = out[0]
    assert r["infohash"] == "e2fce9caf865fcf288284dcabc914021ee0dd23c"  # 转小写
    assert r["seeders"] == 46
    assert r["total_size"] == 1460960454
    assert r["added"] == 1556655442
    assert r["source"] == "apibay"


def test_apibay_cjk_query_filters_recent_fallback(monkeypatch):
    """翻译桥不可用时退化为只用中文原词查询：只保留中文标题行。"""
    from magent import zh2en
    monkeypatch.setattr(zh2en, "translate_zh2en",
                        lambda text, timeout=5.0: None)
    s = ApibaySource()
    with patch.object(s, "_http_get", return_value=json.dumps(APIBAY_ROWS)):
        assert len(s.search("流浪地球")) == 1  # 只保留中文标题行
        assert s.search("") == []
        assert s.search("不存在的关键词xyzzy") == []


RESULT_HTML = """
<div class="list">
<a href="/hash/0123456789abcdef0123456789abcdef01234567" title="流浪地球 1080p BD国语中字.mp4">流浪地球 1080p</a><span>3.3GB</span>
<a href="/detail/abcdef0123456789abcdef0123456789abcdef01">ABC.2026.1080p.mkv</a>
<a href="/other/page">普通链接没有hash</a>
<a href="/hash/0123456789abcdef0123456789abcdef01234567">重复hash应去重</a>
</div>
"""


def test_parse_result_links():
    out = parse_result_links(RESULT_HTML, "test")
    assert len(out) == 2  # 无 hash 链接跳过，重复 hash 去重
    first = out[0]
    assert first["infohash"] == "0123456789abcdef0123456789abcdef01234567"
    assert first["name"] == "流浪地球 1080p BD国语中字.mp4"
    assert first["total_size"] == int(3.3 * 1024**3)
    assert out[1]["name"] == "ABC.2026.1080p.mkv"


def _rdata_html(urls):
    # 真实站点方案：rdata = reverse(base64(json))，JS 端 reverse 后 atob
    payload = json.dumps({"urls": urls, "delay": 3, "mode": "obfuscation"})
    rdata = base64.b64encode(payload.encode()).decode()[::-1]
    return f'<meta name="rdata" content="{rdata}"><title>网址安全中心</title>'


def test_rotating_flow():
    s = HeimaciliSource()
    result_page = '<a href="/hash/1111111111111111111111111111111111111111">片子.mkv</a><span>1.2GB</span>'
    pages = {
        "challenge": _rdata_html(["https://bad.example/", "https://alt2.example/"]),
        "ok": result_page,
    }
    def fake_get(url, timeout=12.0, headers=None):
        if "bad.example" in url:
            raise ConnectionError("blocked")
        if url.startswith("https://alt2.example"):
            return pages["ok"]
        return pages["challenge"]
    with patch.object(s, "_http_get", side_effect=fake_get):
        out = s.search("流浪地球")
    assert len(out) == 1
    assert out[0]["infohash"] == "1" * 40
    assert out[0]["source"] == "heimacili"


def test_rotating_all_fail_returns_empty():
    s = HeimaciliSource()
    with patch.object(s, "_http_get", side_effect=ConnectionError("down")):
        assert s.search("流浪地球") == []


def test_btsow_domain_extraction():
    portal = '<a href="https://tellme.pw/bts">x</a> <a href="https://btsow.com">a</a> <a href="https://btsow.live">b</a>'
    assert extract_domains(portal) == ["https://btsow.com", "https://btsow.live"]


def test_btsow_flow():
    s = BtsowSource()
    result_page = '<a href="/hash/2222222222222222222222222222222222222222">Wandering.Earth.mkv</a><span>27GB</span>'
    def fake_get(url, timeout=12.0, headers=None):
        if "tellme.pw" in url:
            return '<a href="https://btsow.com">bts</a>'
        if url.startswith("https://btsow.com/search/"):
            return result_page
        raise ConnectionError("dead")
    with patch.object(s, "_http_get", side_effect=fake_get):
        out = s.search("wandering")
    assert len(out) == 1
    assert out[0]["infohash"] == "2" * 40
    assert out[0]["total_size"] == int(27 * 1024**3)


def test_apibay_multiword_uses_plus_encoding():
    """apibay q.php 对 %20 会返回哨兵行；必须用 + 编码（回归测试）。"""
    s = ApibaySource()
    seen = []
    def fake_get(url, timeout=12.0, headers=None):
        seen.append(url)
        return json.dumps(APIBAY_ROWS)
    with patch.object(s, "_http_get", side_effect=fake_get):
        s.search("wandering earth")
    assert "%20" not in seen[0], seen[0]
    assert "wandering+earth" in seen[0], seen[0]


def test_apibay_drops_no_results_sentinel():
    """全 0 infohash 的哨兵行不得入库（否则成为僵尸抓取任务）。"""
    s = ApibaySource()
    sentinel = json.dumps([{
        "name": "No results returned", "info_hash": "0" * 40, "seeders": "0",
        "size": "0", "added": "0",
    }])
    with patch.object(s, "_http_get", return_value=sentinel):
        assert s.search("zzzzunfindable123") == []


def test_searchresult_defaults():
    r = SearchResult("A" * 40, source="x")
    assert r["infohash"] == "a" * 40
    assert r["name"] == "" and r["total_size"] == 0 and r["seeders"] is None


def test_is_timeout():
    import socket
    import urllib.error
    from magent.sources.base import _is_timeout
    assert _is_timeout(TimeoutError("timed out"))
    assert _is_timeout(socket.timeout("timed out"))
    assert _is_timeout(urllib.error.URLError(socket.timeout("timed out")))
    assert not _is_timeout(ConnectionResetError("reset"))
    assert not _is_timeout(urllib.error.URLError(ConnectionResetError("reset")))


def test_http_get_no_retry_on_timeout():
    """超时不重试：死站单次等待有界（多域名轮换不会再被放大成分钟级）。"""
    from magent.sources import base
    calls = []
    def boom(req, timeout, proxy=None):
        calls.append(timeout)
        raise TimeoutError("timed out")
    with patch.object(base, "_open", side_effect=boom):
        with pytest.raises(TimeoutError):
            base.SearchSource.http_get_bytes("https://dead.example/x", 3.0)
    assert len(calls) == 1


def test_http_get_retries_transient_reset():
    """连接被重置等瞬态错误仍重试一次。"""
    from magent.sources import base
    calls = []
    def boom(req, timeout, proxy=None):
        calls.append(1)
        raise ConnectionResetError("reset")
    with patch.object(base, "_open", side_effect=boom), \
         patch("magent.sources.base.time.sleep"):
        with pytest.raises(ConnectionResetError):
            base.SearchSource.http_get_bytes("https://flaky.example/x", 3.0)
    assert len(calls) == 2


def test_probe_states():
    from magent.sources.apibay import ApibaySource
    s = ApibaySource()
    with patch.object(s, "_http_get", return_value='[{"name":"x","info_hash":"' + "A" * 40 + '"}]'):
        ok, status, _ = s.probe()
    assert ok and "✅" in status

    lw = HeimaciliSource()
    with patch.object(lw, "_http_get", return_value='<meta name="rdata" content="x">'):
        ok, status, detail = lw.probe()
    assert ok and "JS挑战" in status and "无头" in detail

    with patch.object(s, "_http_get", return_value="Just a moment..."):
        ok, status, _ = s.probe()
    assert ok and "CF盾" in status

    with patch.object(s, "_http_get", side_effect=ConnectionError("down")):
        ok, status, _ = s.probe()
    assert not ok and "不可达" in status


def test_apibay_cjk_translation_bridge(tmp_path, monkeypatch):
    from magent import zh2en
    monkeypatch.setattr(zh2en, "_cache_file", tmp_path / "zh2en.json")
    zh2en._MEM.clear()
    s = ApibaySource()
    rows = json.dumps([
        {"name": "The.Wandering.Earth.2019.1080p.BluRay", "info_hash": "D" * 40,
         "seeders": "30", "size": "5000000000", "added": "1556655442"},
    ])
    def fake_http(url, timeout=12.0, headers=None):
        if "mymemory" in url:
            return json.dumps({"responseData": {"translatedText": "Wandering Earth"}})
        return rows
    # 类级 patch：zh2en 内部走 SearchSource._http_get（类属性），必须拦在类上
    with patch.object(s.__class__.__mro__[1], "_http_get", side_effect=fake_http), \
         patch.object(s, "_http_get", side_effect=fake_http):
        out = s.search("流浪地球")
    assert len(out) == 1  # 中文查询经翻译后命中英文标题
    assert "Wandering" in out[0]["name"]
    assert out[0]["seeders"] == 30
    zh2en._MEM.clear()


def test_apibay_cjk_dual_query_merge(tmp_path, monkeypatch):
    """中文查询：原词与英译并行各查一次，按 infohash 合并去重（两类标题都不漏）。"""
    from magent import zh2en
    monkeypatch.setattr(zh2en, "_cache_file", tmp_path / "zh2en.json")
    zh2en._MEM.clear()
    s = ApibaySource()
    raw = json.dumps([
        {"name": "流浪地球 1080p BD国语中字", "info_hash": "B" * 40,
         "seeders": "12", "size": "3543000000", "added": "1690000000"},
    ])
    en = json.dumps([
        {"name": "The.Wandering.Earth.2019.1080p.BluRay", "info_hash": "D" * 40,
         "seeders": "30", "size": "5000000000", "added": "1556655442"},
    ])
    def fake_http(url, timeout=12.0, headers=None):
        if "mymemory" in url:
            return json.dumps({"responseData": {"translatedText": "Wandering Earth"}})
        return en if "Wandering" in url else raw  # 译名 URL 与中文原词 URL 分流
    with patch.object(s.__class__.__mro__[1], "_http_get", side_effect=fake_http), \
         patch.object(s, "_http_get", side_effect=fake_http):
        out = s.search("流浪地球")
    assert {r["infohash"] for r in out} == {"b" * 40, "d" * 40}
    zh2en._MEM.clear()
