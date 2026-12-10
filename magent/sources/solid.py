"""Solid Torrents 数据源（公开 JSON API，双镜像域）。

API：GET /api/v1/search?q=<关键词>，响应 {"results": [...]}。
字段以实测为准做防御性解析：size 可能是字节数也可能是 "1.5 GB" 字符串，
created 是 ISO 时间；任何字段漂移只丢弃该条，绝不让整个源抛异常。
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse

from .base import SearchResult, SearchSource, parse_size

_MIRRORS = ("https://solidtorrents.to", "https://solidtorrents.net")
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def _parse_added(created) -> int | None:
    m = _DATE.match(str(created or ""))
    if not m:
        return None
    try:
        y, mo, d = (int(x) for x in m.groups())
        return int(time.mktime((y, mo, d, 0, 0, 0, 0, 0, -1)))
    except (ValueError, OverflowError):
        return None


def parse_rows(data) -> list:
    """API 响应 → SearchResult 列表；结构漂移时安全返回已解析部分。"""
    rows = data.get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[SearchResult] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        ih = (r.get("info_hash") or "").lower()
        name = (r.get("title") or "").strip()
        if len(ih) != 40 or not name:
            continue
        size = r.get("size")
        if isinstance(size, str):
            total = parse_size(size)
        else:
            try:
                total = int(size or 0)
            except (TypeError, ValueError):
                total = 0
        try:
            seeders = int(r.get("seeders")) if r.get("seeders") is not None else None
        except (TypeError, ValueError):
            seeders = None
        out.append(SearchResult(ih, name, total, seeders, _parse_added(r.get("created")),
                                source="solid"))
        if len(out) >= 100:
            break
    return out


class SolidTorrentsSource(SearchSource):
    id = "solid"
    name = "Solid Torrents"
    enabled_by_default = True
    site_url = "https://solidtorrents.to"
    probe_url = "https://solidtorrents.to/api/v1/search?q=ubuntu"
    probe_marker = "results"

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        for mirror in _MIRRORS:
            url = f"{mirror}/api/v1/search?" + urllib.parse.urlencode({"q": q})
            try:
                data = json.loads(self._http_get(url, timeout))
            except (ValueError, OSError):
                continue
            rows = parse_rows(data)
            if rows:
                return rows
        return []
