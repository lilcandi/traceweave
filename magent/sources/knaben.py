"""Knaben 元搜索数据源（公开 JSON API，POST 检索）。

API：POST https://api.knaben.eu/api/v1/search
请求体 {"query", "category": "0", "itemsPerPage", "from", "orderBy", "order", "titleOnly"}，
响应 {"data": [{"hash", "name", "sizeBytes", "seeders", "leechers", "time", ...}]}。
（2026-10 实测：旧 knaben.org/eu 的 /api/v1/search 路径已 404，API 迁至 api.knaben.eu；
该域直连被墙，需配合代理使用。）
"""
from __future__ import annotations

import json
import re
import time

from .base import SearchResult, SearchSource, parse_size

_API = "https://api.knaben.eu/api/v1/search"
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def _parse_added(published) -> int | None:
    if isinstance(published, (int, float)) and published > 0:
        return int(published)
    m = _DATE.match(str(published or ""))
    if not m:
        return None
    try:
        y, mo, d = (int(x) for x in m.groups())
        return int(time.mktime((y, mo, d, 0, 0, 0, 0, 0, -1)))
    except (ValueError, OverflowError):
        return None


def parse_hits(data) -> list:
    """API 响应 → SearchResult 列表；字段漂移只丢弃该条，绝不抛异常。"""
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[SearchResult] = []
    for h in rows:
        if not isinstance(h, dict):
            continue
        ih = (h.get("hash") or "").lower()
        name = (h.get("name") or "").strip()
        if len(ih) != 40 or not name:
            continue
        size = h.get("sizeBytes")
        if isinstance(size, str):
            total = parse_size(size)
        else:
            try:
                total = int(size or 0)
            except (TypeError, ValueError):
                total = 0
        try:
            seeders = int(h.get("seeders")) if h.get("seeders") is not None else None
        except (TypeError, ValueError):
            seeders = None
        out.append(SearchResult(ih, name, total, seeders, _parse_added(h.get("time")),
                                source="knaben"))
        if len(out) >= 100:
            break
    return out


class KnabenSource(SearchSource):
    id = "knaben"
    name = "Knaben"
    enabled_by_default = True
    need_proxy = True  # S-6: README 实测结论——不挂代理连不通
    site_url = "https://knaben.org"
    probe_url = "https://knaben.org/"
    probe_marker = "Knaben"

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        body = json.dumps({
            "query": q, "category": "0", "itemsPerPage": 50, "from": 0,
            "orderBy": "seeders", "order": "desc", "titleOnly": False,
        }).encode("utf-8")
        try:
            data = json.loads(self.http_get_bytes(
                _API, timeout,
                headers={"Content-Type": "application/json",
                         "Accept": "application/json"},
                data=body))
        except (ValueError, OSError):
            return []
        return parse_hits(data)
