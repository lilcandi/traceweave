"""AnimeGarden（api.animes.garden）数据源：中文动漫/字幕组聚合 JSON API。

实测：直连约 3.9s，中文关键词命中极好（『葬送的芙莉莲』100 条），
resources[].magnet 直出 base32/hex infohash，需归一化成 40 位 hex
（与 zero_cili.py 的详情解析同构），否则与 hex 源去重失效。
"""
from __future__ import annotations

import json
import re
import urllib.parse
from datetime import datetime

from ..magnet import parse as parse_magnet
from .base import SearchResult, SearchSource

_API = "https://api.animes.garden/resources"
_MAGNET_BTIH = re.compile(
    r"magnet:\?xt=urn:btih:([A-Z2-7]{32}|[0-9a-fA-F]{40})", re.I)


def parse_iso(s) -> int | None:
    if not s or not isinstance(s, str):
        return None
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
    except (ValueError, OverflowError):
        return None


def normalize_btih(magnet: str) -> str | None:
    m = _MAGNET_BTIH.search(magnet or "")
    if not m:
        return None
    p = parse_magnet(f"magnet:?xt=urn:btih:{m.group(1)}")
    return p["infohash"] if p else None


def parse_rows(data) -> list[SearchResult]:
    rows = data.get("resources") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[SearchResult] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        ih = normalize_btih(str(r.get("magnet") or ""))
        name = str(r.get("title") or "").strip()
        if not ih or not name:
            continue
        try:
            size = int(r.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        provider = str(r.get("provider") or "") or None
        out.append(SearchResult(
            ih, name, size, None, parse_iso(r.get("createdAt")),
            source="animegarden", via=provider,
        ))
        if len(out) >= 100:
            break
    return out


class AnimeGardenSource(SearchSource):
    id = "animegarden"
    name = "AnimeGarden (中文动漫)"
    enabled_by_default = True
    need_proxy = False
    probe_url = _API + "?keyword=test"
    probe_marker = '"resources"'
    site_url = "https://animes.garden"
    search_budget = 20.0   # 实测 3.9s，偶发超时给余量

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        url = _API + "?" + urllib.parse.urlencode({"keyword": q})
        # 实测该站偶发读超时（同一查询下次就好了），基类对超时不重试是为
        # 避免死站白等——这里对已知"有时慢"的站单独重试一次，且总耗时仍
        # 受 UI 的 search_budget=20s 硬超时约束，不会拖垮整轮搜索。
        per_attempt = max(6.0, min(timeout, 9.0))  # 两次重试最坏 ~18s，守住 search_budget=20s
        for attempt in (0, 1):
            try:
                data = json.loads(self._http_get(url, per_attempt))
                return parse_rows(data)
            except (ValueError, OSError):
                if attempt == 0:
                    continue
                return []
        return []
