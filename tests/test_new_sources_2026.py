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
    csv = next(s for s in SOURCES if s.id == "csv")
    ag = next(s for s in SOURCES if s.id == "animegarden")
    assert csv.need_proxy is False and ag.need_proxy is False
    assert csv.supports_more is True
