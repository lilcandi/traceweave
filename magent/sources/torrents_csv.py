"""Torrents-CSV（torrents-csv.com）数据源：独立 DHT 索引 JSON API。

实测（2026-12）：/service/search 直连可用、无需代理/挑战；单关键词 25-40 条，
中文命中好（『三体』25 条），与 apibay 是独立索引（ubuntu 结果仅约 17% 重叠）。
首页是 Anubis 类 bot 挑战页，但 API 本身无需挑战；健康检查必须探 API 而非首页。

翻页用 `after=<整数游标>`（`page`/`offset` 无效），响应 next 为下一轮游标。
"""
from __future__ import annotations

import json
import re
import urllib.parse

from .base import SearchResult, SearchSource

_HEX40 = re.compile(r"^[0-9a-fA-F]{40}$")
_API = "https://torrents-csv.com/service/search"


def parse_rows(data) -> tuple[list[SearchResult], int | None]:
    """API 响应 → (结果列表, next 游标)；结构漂移时安全返回已解析部分。"""
    rows = data.get("torrents") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return [], None
    out: list[SearchResult] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        ih = str(r.get("infohash") or "").lower()
        name = str(r.get("name") or "").strip()
        if not _HEX40.match(ih) or ih == "0" * 40 or not name:
            continue
        try:
            size = int(r.get("size_bytes") or 0)
        except (TypeError, ValueError):
            size = 0
        try:
            seeders = int(r.get("seeders")) if r.get("seeders") is not None else None
        except (TypeError, ValueError):
            seeders = None
        try:
            added = int(r.get("created_unix") or 0) or None
        except (TypeError, ValueError):
            added = None
        out.append(SearchResult(ih, name, size, seeders, added, source="csv"))
    nxt = data.get("next")
    if not isinstance(nxt, int) or nxt <= 0:
        nxt = None
    return out, nxt


class TorrentsCsvSource(SearchSource):
    id = "csv"
    name = "Torrents-CSV (DHT)"
    enabled_by_default = True
    need_proxy = False
    probe_url = _API + "?q=test"
    probe_marker = '"torrents"'
    site_url = "https://torrents-csv.com"
    supports_more = True
    initial_pages = 1
    more_rounds = 2          # 实测两页共 40 条，第 3 页返回 0 条到底

    def __init__(self):
        super().__init__()
        self._next: dict[str, int] = {}   # query → 下一轮 after 游标

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        rows, nxt = self._fetch(q, None, timeout)
        if nxt:
            self._next[q] = nxt
        else:
            self._next.pop(q, None)
        return rows

    def search_more(self, query: str, page: int = 1, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        after = self._next.get(q)
        if not after:
            return []
        rows, nxt = self._fetch(q, after, timeout)
        if nxt:
            self._next[q] = nxt
        else:
            self._next.pop(q, None)
        return rows

    def _fetch(self, q: str, after: int | None, timeout: float) -> tuple[list, int | None]:
        params = {"q": q}
        if after:
            params["after"] = str(after)
        url = _API + "?" + urllib.parse.urlencode(params)
        try:
            data = json.loads(self._http_get(url, timeout))
        except (ValueError, OSError):
            return [], None
        return parse_rows(data)
