"""AnimeTosho（feed.animetosho.net）数据源：动漫聚合 JSON API。

实测（2026-12）：直连可用，one piece 75 条、三体 18 条；顶层是 JSON 数组，
info_hash 字段直出 40 位 hex（需小写）；与 AnimeGarden/APIBay/Torrents-CSV
样本 0 重叠，是真新增索引。约 1/3 概率读超时，适配器层重试一次。
"""
from __future__ import annotations

import json
import re
import urllib.parse

from .base import SearchResult, SearchSource

_API = "https://feed.animetosho.net/json"
_HEX40 = re.compile(r"^[0-9a-f]{40}$")


def parse_rows(data) -> list[SearchResult]:
    """顶层 JSON 数组 → SearchResult 列表。"""
    if not isinstance(data, list):
        return []
    out: list[SearchResult] = []
    for r in data:
        if not isinstance(r, dict):
            continue
        ih = str(r.get("info_hash") or "").lower()
        name = str(r.get("title") or "").strip()
        if not _HEX40.match(ih) or ih == "0" * 40 or not name:
            continue
        try:
            size = int(r.get("total_size") or 0)
        except (TypeError, ValueError):
            size = 0
        try:
            seeders = int(r.get("seeders")) if r.get("seeders") is not None else None
        except (TypeError, ValueError):
            seeders = None
        try:
            added = int(r.get("timestamp") or 0) or None
        except (TypeError, ValueError):
            added = None
        out.append(SearchResult(
            ih, name, size, seeders, added, source="animetosho",
            via=str(r.get("article_title") or "") or None,
        ))
        if len(out) >= 100:
            break
    return out


class AnimeToshoSource(SearchSource):
    id = "animetosho"
    name = "AnimeTosho (动漫聚合)"
    enabled_by_default = True
    need_proxy = False
    probe_url = "https://feed.animetosho.net/rss?q=ubuntu"
    probe_marker = "<rss"
    site_url = "https://animetosho.org"
    search_budget = 20.0

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        url = _API + "?" + urllib.parse.urlencode({"q": q, "page": 1})
        per_attempt = max(6.0, min(timeout, 9.0))
        for attempt in (0, 1):
            try:
                data = json.loads(self._http_get(url, per_attempt))
                return parse_rows(data)
            except (ValueError, OSError):
                if attempt == 0:
                    continue
                return []
        return []
