"""三个 JSON API 源（solid / knaben / yts）的离线测试（全部打桩，不碰真实网络）。

fixture 按各站公开 API 的响应结构构造，字段名/嵌套层级与文档一致。
解析逻辑是防御性的：字段漂移只丢弃该条，网络异常一律转空列表（契约）。
"""
import json
from unittest.mock import patch

from magent.sources.knaben import KnabenSource, parse_hits
from magent.sources.solid import SolidTorrentsSource, parse_rows
from magent.sources.yts import YtsSource, parse_movies

SOLID_JSON = json.dumps({"results": [
    {"info_hash": "3F6442A466CC5C06EE999196DE674E1A749602ED",
     "title": "Ubuntu 24.04 LTS Desktop amd64.iso",
     "size": 6110416896, "seeders": 42, "leechers": 3,
     "created": "2024-08-15T10:00:00+00:00"},
    {"info_hash": "short", "title": "坏条目：hash 长度不对"},
    {"title": "坏条目：没有 hash"},
    {"info_hash": "5C56A90DE13CEFCA434E8B727E5201282614785C",
     "title": "String size 条目", "size": "1.5 GB", "seeders": "7",
     "created": "2023-11-08T01:02:03Z"},
]})

KNABEN_JSON = json.dumps({"data": [
    {"hash": "3F6442A466CC5C06EE999196DE674E1A749602ED",
     "name": "Ubuntu 24.04 LTS", "sizeBytes": 6110416896, "seeders": 88,
     "time": 1723716000},
    {"hash": "5C56A90DE13CEFCA434E8B727E5201282614785C",
     "name": "Debian 12 netinst", "sizeBytes": "3.7 GB", "seeders": None,
     "time": "2023-11-08T01:02:03Z"},
]})

YTS_JSON = json.dumps({"status": "ok", "data": {"movie_count": 1, "movies": [
    {"title": "The Wandering Earth", "title_long": "The Wandering Earth (2019)",
     "torrents": [
         {"hash": "3F6442A466CC5C06EE999196DE674E1A749602ED",
          "title": "The.Wandering.Earth.2019.1080p.WEBRip.x264",
          "quality": "1080p", "size": "2.0 GB", "size_bytes": 2147483648,
          "seeds": 120, "date_uploaded": "2023-11-08 01:02:03"},
         {"hash": "short", "title": "坏 hash"},
         {"hash": "5C56A90DE13CEFCA434E8B727E5201282614785C",
          "title": "Unrelated.Release.720p", "quality": "720p",
          "size_bytes": 100, "seeds": 5, "date_uploaded": None},
     ]}]}})

TOKENS = ["wandering", "earth"]


# ---- solid ----

def test_solid_parse_rows():
    rows = parse_rows(json.loads(SOLID_JSON))
    assert len(rows) == 2, "坏 hash 条目必须被丢弃"
    r0 = rows[0]
    assert r0["infohash"] == "3f6442a466cc5c06ee999196de674e1a749602ed"  # 小写归一化
    assert r0["total_size"] == 6110416896          # 字节数直出
    assert r0["seeders"] == 42
    assert r0["added"] is not None                 # ISO 时间被解析
    r1 = rows[1]
    assert r1["total_size"] == int(1.5 * 1024**3)  # 字符串体积走 parse_size
    assert r1["seeders"] == 7                      # 字符串数字也能转


def test_solid_search_and_failure():
    s = SolidTorrentsSource()
    with patch.object(s, "_http_get", return_value=SOLID_JSON):
        out = s.search("ubuntu")
    assert len(out) == 2 and out[0]["source"] == "solid"
    assert s.search("  ") == []
    with patch.object(s, "_http_get", side_effect=OSError("boom")):
        assert s.search("ubuntu") == []            # 网络失败必须返回 []


# ---- knaben ----

def test_knaben_parse_hits():
    rows = parse_hits(json.loads(KNABEN_JSON))
    assert len(rows) == 2
    r0 = rows[0]
    assert r0["infohash"] == "3f6442a466cc5c06ee999196de674e1a749602ed"
    assert r0["added"] == 1723716000               # epoch 秒直出
    r1 = rows[1]
    assert r1["added"] is not None                 # ISO 串兜底解析
    assert r1["seeders"] is None                   # null 不能变成 0 误导排序


def test_knaben_search_uses_post_body():
    """Knaben 走 POST JSON API：请求体必须带上查询词与排序参数。"""
    s = KnabenSource()
    seen = {}

    def fake_get_bytes(url, timeout=12.0, headers=None, proxy=None, data=None):
        seen["url"], seen["data"] = url, data
        return KNABEN_JSON.encode("utf-8")

    with patch.object(s, "http_get_bytes", side_effect=fake_get_bytes):
        out = s.search("ubuntu")
    assert len(out) == 2 and out[0]["source"] == "knaben"
    assert "api.knaben.eu/api/v1/search" in seen["url"]
    assert b"ubuntu" in (seen["data"] or b"") and b"seeders" in (seen["data"] or b"")


def test_knaben_network_failure():
    s = KnabenSource()
    with patch.object(s, "http_get_bytes", side_effect=OSError("boom")):
        assert s.search("ubuntu") == []


# ---- yts ----

def test_yts_parse_movies_relevance_filter():
    """一部电影多个清晰度各算一条，但无关发布名要被相关性过滤掉。"""
    rows = parse_movies(json.loads(YTS_JSON), TOKENS)
    assert len(rows) == 1, f"无关条目未被过滤: {[r['name'] for r in rows]}"
    r = rows[0]
    assert r["infohash"] == "3f6442a466cc5c06ee999196de674e1a749602ed"
    assert r["total_size"] == 2147483648           # size_bytes 优先
    assert r["seeders"] == 120
    assert r["added"] is not None


def test_yts_search_translates_chinese_query():
    """中文查询先经翻译桥转英文，再拿译名的词元做相关性过滤。"""
    s = YtsSource()
    with patch("magent.zh2en.translate_zh2en", return_value="The Wandering Earth"), \
         patch.object(s, "_http_get", return_value=YTS_JSON) as m:
        out = s.search("流浪地球")
    assert len(out) == 1
    assert "query_term=The+Wandering+Earth" in m.call_args[0][0] or \
        "query_term=The%20Wandering+Earth" in m.call_args[0][0]


def test_yts_search_and_failure():
    s = YtsSource()
    with patch("magent.zh2en.translate_zh2en", return_value=None), \
         patch.object(s, "_http_get", return_value=YTS_JSON):
        out = s.search("wandering earth")
    assert len(out) == 1 and out[0]["source"] == "yts"
    assert s.search("  ") == []
    with patch.object(s, "_http_get", side_effect=OSError("boom")):
        assert s.search("ubuntu") == []


def test_yts_all_mirrors_down_returns_empty():
    s = YtsSource()
    with patch.object(s, "_http_get", return_value="not json at all"):
        assert s.search("ubuntu") == []            # 解析失败也必须返回 []
