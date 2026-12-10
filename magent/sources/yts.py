"""YTS 数据源（电影向，公开 JSON API，多镜像域）。

API：GET /api/v2/list_movies.json?query_term=<q>&limit=50&sort_by=seeds，
响应 data.movies[].torrents[] 里每个清晰度一条：hash 即 40 位 infohash。
只索引电影，故中文查询先经翻译桥转英文（与 apibay 同一机制）。
站点检索基于 IMDb，结果可能偏题，按拉丁词元做相关性过滤。
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse

from .base import SearchResult, SearchSource, parse_size

_MIRRORS = ("https://yts.mx", "https://yts.lt", "https://yts.bz")
_TOKEN = re.compile(r"[a-z0-9]{2,}")
_UPLOADED = re.compile(r"(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})")


def _relevant(name: str, tokens: list[str]) -> bool:
    return all(t in name.lower() for t in tokens) if tokens else True


def _parse_added(uploaded) -> int | None:
    m = _UPLOADED.match(str(uploaded or ""))
    if not m:
        return None
    try:
        y, mo, d, h, mi, s = (int(x) for x in m.groups())
        return int(time.mktime((y, mo, d, h, mi, s, 0, 0, -1)))
    except (ValueError, OverflowError):
        return None


def parse_movies(data, tokens: list[str]) -> list:
    """API 响应 → SearchResult 列表；一部电影多个清晰度各算一条。"""
    movies = None
    if isinstance(data, dict):
        movies = (data.get("data") or {}).get("movies")
    if not isinstance(movies, list):
        return []
    out: list[SearchResult] = []
    for mv in movies:
        if not isinstance(mv, dict):
            continue
        base_title = (mv.get("title_long") or mv.get("title") or "").strip()
        for t in mv.get("torrents") or []:
            if not isinstance(t, dict):
                continue
            ih = (t.get("hash") or "").lower()
            if len(ih) != 40:
                continue
            # 发布名（如 "The.Wandering.Earth.2019.1080p..."）优先，缺了用电影名+清晰度
            name = (t.get("title") or "").strip() or \
                f"{base_title} {t.get('quality') or ''}".strip()
            if not name or not _relevant(name, tokens):
                continue
            size = t.get("size_bytes")
            if size:
                try:
                    total = int(size)
                except (TypeError, ValueError):
                    total = 0
            else:
                total = parse_size(t.get("size") or "")
            try:
                seeders = int(t.get("seeds")) if t.get("seeds") is not None else None
            except (TypeError, ValueError):
                seeders = None
            out.append(SearchResult(ih, name, total, seeders,
                                    _parse_added(t.get("date_uploaded")),
                                    source="yts"))
            if len(out) >= 100:
                return out
    return out


class YtsSource(SearchSource):
    id = "yts"
    name = "YTS 电影"
    enabled_by_default = True
    site_url = "https://yts.mx"
    probe_url = "https://yts.mx/api/v2/list_movies.json?limit=1"
    probe_marker = "movies"

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        if any("\u4e00" <= ch <= "\u9fff" for ch in q):
            # YTS 索引是英文发布名：中文先转英文译名（失败则原词照查，多半 0 结果）
            try:
                from .. import zh2en
                q = zh2en.translate_zh2en(q, timeout=5.0) or q
            except Exception:
                pass
        tokens = _TOKEN.findall(q.lower())
        for mirror in _MIRRORS:
            url = f"{mirror}/api/v2/list_movies.json?" + urllib.parse.urlencode(
                {"query_term": q, "limit": 50, "sort_by": "seeds"})
            try:
                data = json.loads(self._http_get(url, timeout))
            except (ValueError, OSError):
                continue
            rows = parse_movies(data, tokens)
            if rows:
                return rows
        return []
