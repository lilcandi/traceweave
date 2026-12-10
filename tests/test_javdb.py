import json
from unittest.mock import patch

from magent import javdb

SEARCH_HTML = """
<div class="movie-list h cols-4 vcols-8">
 <div class="item">
  <a href="/v/2ma7pq" class="box" title="Kカップ秘書 SONE-248">
   <div class="cover"><img loading="lazy" src="https://c0.jdbstatic.com/covers/2m/2ma7pq.jpg" /></div>
   <div class="video-title"><strong>SONE-248</strong> Kカップ秘書はなめくじ</div>
  </a>
 </div>
 <div class="item">
  <a href="/v/2ma7pq" class="box" title="dup">
   <div class="cover"><img src="https://c0.jdbstatic.com/covers/x.jpg" /></div>
   <div class="video-title"><strong>DUP-001</strong> dup</div>
  </a>
 </div>
</div>
"""

DETAIL_HTML = """
<h2 class="title"><strong>SONE-248</strong> Kカップ秘書はなめくじ</h2>
<img class="video-cover" src="https://c0.jdbstatic.com/covers/2m/2ma7pq.jpg">
<div class="item odd" data-rank="0" data-size="6900" data-files="4" data-date="20240710">
  <div class="magnet-name">
    <a href="magnet:?xt=urn:btih:8268d1cb6274b77f85202ae8d06c9406dd5e3cdb&amp;dn=[j]">
      <span class="name">SONE-248-UC.torrent.无码破解</span>
      <div class="tags"><span class="tag is-primary">HD</span><span class="tag">字幕</span></div>
    </a>
  </div>
</div>
<div class="item even" data-rank="1" data-size="5900" data-files="2" data-date="20240711">
  <div class="magnet-name">
    <a href="magnet:?xt=urn:btih:9268d1cb6274b77f85202ae8d06c9406dd5e3cdb&amp;dn=[j]">
      <span class="name">SONE-248-C.torrent</span>
      <div class="tags"><span class="tag">高清</span></div>
    </a>
  </div>
</div>
"""


def test_search_parse():
    with patch.object(javdb.SearchSource, "_http_get", return_value=SEARCH_HTML):
        out = javdb.search("SONE-248")
    assert len(out) == 1  # 重复磁贴去重
    r = out[0]
    assert r["v_url"] == "https://javdb.com/v/2ma7pq"
    assert r["code"] == "SONE-248"
    assert "Kカップ秘書" in r["title"]
    assert r["cover"].endswith("2ma7pq.jpg")


def test_detail_parse():
    with patch.object(javdb.SearchSource, "_http_get", return_value=DETAIL_HTML):
        d = javdb.detail("https://javdb.com/v/2ma7pq")
    assert d["title"].startswith("SONE-248")
    assert len(d["magnets"]) == 2
    mg = d["magnets"][0]
    assert mg["link"].startswith("magnet:?xt=urn:btih:8268d1cb")
    assert "&amp;" not in mg["link"]  # 实体已还原
    assert mg["size_mb"] == 6900
    assert mg["date"] == "20240710"
    assert "HD" in mg["tags"]


def test_detail_no_magnets():
    with patch.object(javdb.SearchSource, "_http_get", return_value="<html></html>"):
        d = javdb.detail("https://javdb.com/v/xxxxxx")
    assert d["magnets"] == []
