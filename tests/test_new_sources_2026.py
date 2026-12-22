"""新增直连源：Torrents-CSV / AnimeGarden 的离线解析测试。"""
import json

from magent.magnet import parse as parse_magnet
from magent.sources.animegarden import (
    AnimeGardenSource, normalize_btih, parse_rows as parse_ag,
)
from magent.sources.torrents_csv import TorrentsCsvSource, parse_rows as parse_csv


def test_torrents_csv_parse_rows():
    data = {"torrents": [
        {"infohash": "A" * 40, "name": "Ubuntu 24.04", "size_bytes": 5000000000,
         "created_unix": 1700000000, "seeders": 23},
        {"infohash": "0" * 40, "name": "sentinel", "size_bytes": 0},
        {"infohash": "B" * 40, "name": "三体 S01E01", "size_bytes": 1200000000,
         "created_unix": 1710000000, "seeders": 5},
    ], "next": 855893}
    rows, nxt = parse_csv(data)
    assert nxt == 855893
    assert len(rows) == 2
    assert rows[0]["infohash"] == "a" * 40
    assert rows[0]["total_size"] == 5000000000
    assert rows[0]["seeders"] == 23
    assert rows[0]["added"] == 1700000000
    assert rows[0]["source"] == "csv"
    assert rows[1]["name"] == "三体 S01E01"


def test_torrents_csv_no_result_not_failure():
    rows, nxt = parse_csv({"torrents": [], "next": None})
    assert rows == [] and nxt is None


def test_animegarden_base32_normalization():
    cap = "HAPCP7A3K4IAUG3VXLUHIWEWZOSSEASL"
    ih = normalize_btih(f"magnet:?xt=urn:btih:{cap}")
    assert ih and len(ih) == 40
    assert ih == parse_magnet(f"magnet:?xt=urn:btih:{cap}")["infohash"]


def test_animegarden_parse_rows():
    data = {"status": "ok", "resources": [
        {"title": "[DBD-Raws] 葬送的芙莉莲", "magnet":
         "magnet:?xt=urn:btih:HAPCP7A3K4IAUG3VXLUHIWEWZOSSEASL",
         "size": 18790481920, "createdAt": "2024-11-17T16:14:00.000Z",
         "provider": "dmhy"},
        {"title": "no magnet", "magnet": "", "size": 1},
    ]}
    rows = parse_ag(data)
    assert len(rows) == 1
    assert rows[0]["name"].endswith("葬送的芙莉莲")
    assert rows[0]["total_size"] == 18790481920
    assert rows[0]["added"] > 0
    assert rows[0]["via"] == "dmhy"
    assert rows[0]["source"] == "animegarden"


def test_new_sources_registered():
    from magent.sources import SOURCES
    ids = {s.id for s in SOURCES}
    assert "csv" in ids and "animegarden" in ids
    assert "animetosho" in ids and "eztv" in ids
    csv = next(s for s in SOURCES if s.id == "csv")
    ag = next(s for s in SOURCES if s.id == "animegarden")
    assert csv.need_proxy is False and ag.need_proxy is False
    assert csv.supports_more is True


def test_animetosho_parse_rows():
    from magent.sources.animetosho import parse_rows as parse_at
    data = [
        {"info_hash": "7DE33B7B" + "A" * 32, "title": "Three Body S01",
         "total_size": 1234567890, "seeders": 42, "timestamp": 1700000000,
         "article_title": "nBT"},
        {"info_hash": "0" * 40, "title": "sentinel"},
        {"info_hash": "bad", "title": "bad hash"},
    ]
    rows = parse_at(data)
    assert len(rows) == 1
    assert rows[0]["infohash"] == ("7de33b7b" + "a" * 32)
    assert rows[0]["total_size"] == 1234567890
    assert rows[0]["seeders"] == 42
    assert rows[0]["via"] == "nBT"


def test_eztv_parse_local_filter():
    from magent.sources.eztv import parse_rows as parse_ez
    data = {"torrents": [
        {"hash": "B" * 40, "title": "The Walking Dead S01", "size_bytes": "1000",
         "seeds": 5, "date_released_unix": 1600000000},
        {"hash": "C" * 40, "title": "Sister Wives S03", "size_bytes": "2000",
         "seeds": 3, "date_released_unix": 1600000001},
    ]}
    rows_all = parse_ez(data, [])   # 空 token 不再放行（防无关结果）
    assert len(rows_all) == 0
    rows_filtered = parse_ez(data, ["walking", "dead"])
    assert len(rows_filtered) == 1
    assert rows_filtered[0]["infohash"] == "b" * 40
    assert rows_filtered[0]["total_size"] == 1000


def test_eztv_chinese_query_returns_no_unrelated_results(monkeypatch):
    """EZTV 的 search= 参数无效；中文查询不应把最新剧集流当结果返回。"""
    import sys
    from magent.sources import eztv

    def _no_translate(*a, **k):
        return ""
    monkeypatch.setattr(sys.modules["magent.zh2en"], "translate_zh2en",
                        _no_translate, raising=False)
    # 翻译失败 → 无英文 token → 直接返回空，不发起网络请求
    assert eztv.EztvSource().search("大师抄底", timeout=5) == []


def test_eztv_relevance_requires_tokens():
    from magent.sources.eztv import _relevant
    assert _relevant("The Vampire Lestat S01E07", []) is False  # 空 token 绝不放行
    assert _relevant("The Vampire Lestat S01E07", ["vampire"]) is True
    assert _relevant("The Vampire Lestat S01E07", ["ubuntu"]) is False
