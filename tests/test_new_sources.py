"""三个 2026-09-12 新增源的离线测试（全部打桩，不碰真实网络）。

fixture 全部照抄实测响应片段（字段名/嵌套结构原样），
所以这些断言真能拦住"站点改版导致解析静默失效"——即本项目最怕的那类 bug。
"""
from unittest.mock import patch

from magent.sources.bitsearch import BitsearchSource
from magent.sources.dmhy import DmhySource
from magent.sources.nyaa import NyaaSource

# ---- 实测响应片段 ----

NYAA_RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss xmlns:nyaa="https://nyaa.si/xmlns/nyaa" version="2.0"><channel>
<item>
	<title>[Devil-fansub] Sintel 2010[BluRay][B8D00F91]</title>
	<link>https://nyaa.si/download/567811.torrent</link>
	<guid isPermaLink="true">https://nyaa.si/view/567811</guid>
	<pubDate>Tue, 24 Jun 2014 15:15:00 -0000</pubDate>
	<nyaa:seeders>24</nyaa:seeders>
	<nyaa:leechers>3</nyaa:leechers>
	<nyaa:infoHash>d8ffc008b02c79e68510afaa851838b604d7ba70</nyaa:infoHash>
	<nyaa:category>Anime - English-translated</nyaa:category>
	<nyaa:size>523.5 MiB</nyaa:size>
</item>
<item>
	<title>坏条目：没有 infoHash，必须被丢弃</title>
	<pubDate>Mon, 01 Jan 2024 00:00:00 -0000</pubDate>
	<nyaa:size>1 GB</nyaa:size>
</item>
<item>
	<title>坏条目：infoHash 长度不对（39 位），也必须被丢弃</title>
	<pubDate>Mon, 01 Jan 2024 00:00:00 -0000</pubDate>
	<nyaa:infoHash>d8ffc008b02c79e68510afaa851838b604d7ba7</nyaa:infoHash>
	<nyaa:size>2 GB</nyaa:size>
</item>
</channel></rss>"""

DMHY_RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel>
<item>
<title><![CDATA[[Skymoon-Raws][One Piece 海賊王][1177][1080p][MKV]]]></title>
<link>http://share.dmhy.org/topics/view/726562_One_Piece.html</link>
<pubDate>Tue, 08 Sep 2026 01:08:08 +0800</pubDate>
<description><![CDATA[<div>一些说明</div>]]></description>
<enclosure url="magnet:?xt=urn:btih:PGX2R4LPSXVCAI2GUGAKJ5OGCPPWAPMA&amp;dn=&amp;tr=http%3A%2F%2Ftracker.example%2Fannounce" length="1" type="application/x-bittorrent" >
</item>
</channel></rss>"""

# 照抄实测结构：title 是**原文**（不 percent-encode），同一 hash 会重复出现，
# 含 & 的标题在 HTML 里写作 &amp;（这正是需要 html.unescape 的原因）。
BITSEARCH_HTML = """<!DOCTYPE html><html><body>
<div class="hidden sm:flex">
<a href="/download/torrent/3F6442A466CC5C06EE999196DE674E1A749602ED?title=[SubsPlease] One Piece - 1168 (1080p) [0A043BA1].mkv">Torrent</a>
<a href="magnet:?xt=urn:btih:3F6442A466CC5C06EE999196DE674E1A749602ED&amp;dn=%5BBitsearch.to%5D">Magnet</a>
</div>
<div class="hidden sm:flex">
<a href="/download/torrent/5C56A90DE13CEFCA434E8B727E5201282614785C?title=Another.Release.720p.mkv">Torrent</a>
</div>
<div class="hidden sm:flex">
<a href="/download/torrent/3F6442A466CC5C06EE999196DE674E1A749602ED?title=Dup row">Torrent</a>
</div>
<div class="hidden sm:flex">
<a href="/download/torrent/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA?title=Tom &amp; Jerry 1080p.mkv">Torrent</a>
</div>
</body></html>"""


# ---- nyaa ----

def test_nyaa_parses_infohash_directly():
    """nyaa 的 infoHash 在 RSS 里直出，不需要抓详情页。"""
    s = NyaaSource()
    with patch.object(s, "_http_get", return_value=NYAA_RSS):
        out = s.search("Sintel")
    assert len(out) == 1, f"应只保留带 infoHash 的条目，得到 {len(out)}"
    r = out[0]
    assert r["infohash"] == "d8ffc008b02c79e68510afaa851838b604d7ba70"
    assert r["name"] == "[Devil-fansub] Sintel 2010[BluRay][B8D00F91]"
    assert r["total_size"] == int(523.5 * 1024**2)
    assert r["seeders"] == 24
    assert r["source"] == "nyaa"
    assert r["added"] is not None      # pubDate 被解析成时间戳


def test_nyaa_empty_query_and_network_error():
    s = NyaaSource()
    assert s.search("   ") == []
    with patch.object(s, "_http_get", side_effect=OSError("boom")):
        assert s.search("x") == []


# ---- dmhy ----

def test_dmhy_normalizes_base32_magnet():
    """dmhy 的 magnet 是 base32，必须归一化成 40 位 hex，否则去重会失效。"""
    s = DmhySource()
    with patch.object(s, "_http_get", return_value=DMHY_RSS):
        out = s.search("one piece")
    assert len(out) == 1
    r = out[0]
    assert len(r["infohash"]) == 40 and r["infohash"].isalnum()
    assert r["infohash"] == "79afa8f16f95ea202346a180a4f5c613df603d80"  # parse 归一化结果
    # CDATA 包裹必须剥干净：不能残留 <![CDATA[ 或 ]]>
    assert r["name"] == "[Skymoon-Raws][One Piece 海賊王][1177][1080p][MKV]"
    assert "CDATA" not in r["name"]
    assert r["source"] == "dmhy"
    assert r["added"] is not None
    # enclosure 的 length 恒为 1，不可信，不能当成体积
    assert r["total_size"] == 0


# ---- bitsearch ----

def test_bitsearch_dedupes_and_lowercases():
    """同一 hash 在页面里出现两次（下载按钮 + magnet 链接），必须去重。"""
    s = BitsearchSource()
    with patch.object(s, "_http_get", return_value=BITSEARCH_HTML):
        out = s.search("one piece")
    assert len(out) == 3, f"重复 hash 未被去重：{len(out)}"
    ihs = [r["infohash"] for r in out]
    assert ihs == ["3f6442a466cc5c06ee999196de674e1a749602ed",
                   "5c56a90de13cefca434e8b727e5201282614785c",
                   "a" * 40]                                   # 统一小写
    assert out[0]["source"] == "bitsearch"


def test_bitsearch_unescapes_html_entities_in_title():
    """标题里的 &amp; 必须还原成 &，否则展示出来是 'Tom &amp; Jerry'。"""
    s = BitsearchSource()
    with patch.object(s, "_http_get", return_value=BITSEARCH_HTML):
        out = s.search("one piece")
    names = {r["infohash"]: r["name"] for r in out}
    assert names["a" * 40] == "Tom & Jerry 1080p.mkv", names["a" * 40]
    assert "&amp;" not in names["a" * 40]


# ---- 注册表 ----

def test_all_sources_registered_and_unique():
    """全部源都要在注册表里，id 不能重名（UI 的启停开关按 id 存）。"""
    from magent.sources import SOURCES
    ids = [s.id for s in SOURCES]
    assert ids == ["apibay", "0cili", "heimabo", "csv", "animegarden",
                   "animetosho", "eztv", "nyaa", "dmhy", "bitsearch",
                   "solid", "knaben", "yts", "btsow", "btmovi", "heimacili"], ids
    assert len(ids) == len(set(ids))
    for s in SOURCES:
        assert s.name and s.site_url and s.probe_url, f"{s.id} 元信息不全"


def test_source_display_names_unique():
    """显示名不能重名：下拉框/源状态栏都按 name 展示，重名会出现两个一样的项。

    真实事故：heimabo 与 heimacili 都叫「黑马磁力」，UI 上无法区分。
    """
    from magent.sources import SOURCES
    names = [s.name for s in SOURCES]
    dupes = {n for n in names if names.count(n) > 1}
    assert not dupes, f"源显示名重复：{sorted(dupes)}"


def test_source_network_failure_never_raises():
    """任何源在完全抓不到东西时都必须返回 []，不能把异常抛给 UI。

    这是 SearchSource 基类写明的契约（单个源挂掉不能影响其它源与界面）。
    """
    from magent.sources import SOURCES
    for s in SOURCES:
        with patch.object(s, "_http_get", return_value=""), \
             patch.object(s, "http_get_bytes", return_value=b""), \
             patch.object(s, "_get", return_value="", create=True), \
             patch.object(s, "_collect_rows", return_value=[], create=True), \
             patch("magent.zh2en.translate_zh2en", return_value=None):
            assert s.search("test") == [], f"{s.id} 空响应时未返回 []"


def test_slow_detail_sources_declare_hard_budget():
    """两段式抓详情的源必须声明更大的硬超时，否则并发搜索时会被提前放弃。

    heimabo 单独一轮实测 17s（挑战 + 列表 + 串行 10 个详情），
    默认 web_timeout+10s 在 9 源并发时会把它杀掉。
    """
    from magent.sources import SOURCES
    slow = {s.id: s.search_budget for s in SOURCES
            if s.id in ("heimabo", "0cili")}
    assert set(slow) == {"heimabo", "0cili"}
    assert all(v >= 30 for v in slow.values()), slow
