import json
from unittest.mock import patch

from magent.sources.zero_cili import (
    WujiSource, date_to_ts, extract_infohash_from_detail, parse_rows,
)

CILI_LIST = """
<table>
<tr>
  <td class="result-title"><a href="/!hkmA"><mark>流浪</mark><mark>地球</mark>2-2023 国语中英双字@1080P</a></td>
  <td class="result-meta"><div>3.91GB</div><div class="result-date">2023-04-14</div></td>
</tr>
<tr>
  <td class="result-title"><a href="/!jVP8">流浪地球1-H265-1080P.mp4</a></td>
  <td class="result-meta"><div>5.42GB</div><div class="result-date">2026-08-06</div></td>
</tr>
</table>
"""

CILI_DETAIL = (
    '<html><a href="magnet:?xt=urn:btih:BD55FF89A12F9F476C50FB046E0330402A7B5308'
    '&amp;dn=%E6%B5%81%E6%B5%AA%E5%9C%B0%E7%90%83">复制磁力</a></html>'
)


def test_parse_rows():
    rows = parse_rows(CILI_LIST)
    assert len(rows) == 2
    assert rows[0]["path"] == "/!hkmA"
    assert rows[0]["title"] == "流浪地球2-2023 国语中英双字@1080P"  # <mark> 已剥除
    assert rows[0]["size"] == int(3.91 * 1024**3)
    assert rows[0]["date"] == "2023-04-14"
    assert rows[1]["size"] == int(5.42 * 1024**3)


def test_parse_rows_empty():
    assert parse_rows("<html>无结果</html>") == []
    assert parse_rows("") == []


def test_detail_infohash():
    ih = extract_infohash_from_detail(CILI_DETAIL)
    assert ih == "bd55ff89a12f9f476c50fb046e0330402a7b5308"  # 大写归小写
    # 仅 v2 magnet（btmh）无法得到 v1 hash → None
    assert extract_infohash_from_detail('magnet:?xt=urn:btmh:2200' + "ab" * 32) is None
    assert extract_infohash_from_detail("没有磁力") is None


def test_date_to_ts():
    assert date_to_ts("2023-04-14") is not None
    assert date_to_ts("bad") is None


def test_wuji_flow():
    s = WujiSource()
    def fake_get(url, timeout=12.0, headers=None):
        if "/search?q=" in url:
            return CILI_LIST
        if "/!hkmA" in url:
            return CILI_DETAIL
        if "/!jVP8" in url:
            raise ConnectionError("detail fail")  # 详情失败该条被丢弃
        raise AssertionError(url)
    with patch.object(s, "_http_get", side_effect=fake_get):
        out = s.search("流浪地球")
    assert len(out) == 1
    r = out[0]
    assert r["infohash"] == "bd55ff89a12f9f476c50fb046e0330402a7b5308"
    assert r["source"] == "0cili"
    assert r["total_size"] == int(3.91 * 1024**3)
    assert r["added"] == date_to_ts("2023-04-14")
    assert r["detail"].endswith("/!hkmA")


def test_wuji_all_domains_down():
    s = WujiSource()
    with patch.object(s, "_http_get", side_effect=ConnectionError("down")):
        assert s.search("流浪地球") == []
        assert s.search_more("流浪地球") == []


def test_wuji_search_more_translated_round(tmp_path, monkeypatch):
    """继续搜索 = 换英文译名再搜一轮。"""
    import urllib.parse
    from magent import zh2en
    monkeypatch.setattr(zh2en, "_cache_file", tmp_path / "zh2en.json")
    zh2en._MEM.clear()
    s = WujiSource()
    result_page = ('<tr><td class="result-title"><a href="/!en001">'
                   'The.Wandering.Earth.2.2023.2160p.mkv</a></td>'
                   '<td class="result-meta"><div>20GB</div>'
                   '<div class="result-date">2023-05-01</div></td></tr>')
    detail = 'magnet:?xt=urn:btih:' + "9" * 40

    def fake_get(url, timeout=12.0, headers=None):
        if "mymemory" in url:
            return json.dumps({"responseData": {"translatedText": "Wandering Earth"}})
        if "/!en001" in url:
            return detail
        if "q=Wandering%20Earth" in url or "q=Wandering Earth" in url \
                or urllib.parse.unquote(url).endswith("q=Wandering Earth"):
            return result_page
        return CILI_LIST

    # zh2en 走类级 SearchSource._http_get，需类级 patch；实例 patch 罩住适配器自身
    with patch.object(WujiSource.__mro__[1], "_http_get", side_effect=fake_get), \
         patch.object(s, "_http_get", side_effect=fake_get):
        out = s.search_more("流浪地球")
    assert len(out) == 1
    assert out[0]["infohash"] == "9" * 40
    assert out[0]["source"] == "0cili"
    # 纯英文查询无翻译空间 → 空结果
    assert s.search_more("wandering earth") == []
    zh2en._MEM.clear()
