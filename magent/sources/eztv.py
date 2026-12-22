"""EZTV（eztvx.to）数据源：剧集 JSON API，需 curl_cffi Chrome TLS 指纹。

实测（2026-12）：urllib 对该域握手超时，curl_cffi impersonate=chrome 可通；
`search=` 参数无效（永远返回最新剧集），只能抓最新 50 条后按标题本地过滤。
冷门/老剧集搜不到，这是站点限制不是适配器 bug。page=N 翻页有效。
"""
from __future__ import annotations

import json
import re
import urllib.parse

from .base import SearchResult, SearchSource, to_int

_API = "https://eztvx.to/api/get-torrents"
_TOKEN = re.compile(r"[a-z0-9]{2,}")


def _relevant(name: str, tokens: list[str]) -> bool:
    # 无有效英文 token 时绝不放行——EZTV 的 search= 参数无效，返回的是
    # 最新剧集流；放行等于把无关内容混入搜索结果（实测中文词导致满屏美剧）
    return bool(tokens) and all(t in name.lower() for t in tokens)


def parse_rows(data, tokens: list[str]) -> list[SearchResult]:
    rows = data.get("torrents") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[SearchResult] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        ih = str(r.get("hash") or "").lower()
        name = str(r.get("title") or r.get("filename") or "").strip()
        if not re.fullmatch(r"[0-9a-f]{40}", ih) or not name or not _relevant(name, tokens):
            continue
        try:
            added = int(r.get("date_released_unix") or 0) or None
        except (TypeError, ValueError):
            added = None
        out.append(SearchResult(ih, name, to_int(r.get("size_bytes")),
                                to_int(r.get("seeds")) or None, added, source="eztv"))
        if len(out) >= 100:
            break
    return out


class EztvSource(SearchSource):
    id = "eztv"
    name = "EZTV (剧集)"
    enabled_by_default = True
    need_proxy = False
    probe_url = _API + "?limit=1"
    probe_marker = '"torrents"'
    site_url = "https://eztvx.to"
    search_budget = 20.0
    supports_more = True
    initial_pages = 1
    more_rounds = 3

    def _get(self, url: str, timeout: float) -> str:
        try:
            from curl_cffi import requests as cffi
            resp = cffi.get(url, impersonate="chrome", timeout=timeout)
            return resp.text
        except ImportError:
            # curl_cffi 未装（可选组件场景）：退回项目 HTTP 层，可能超时但不崩
            return self._http_get(url, timeout)

    def _fetch(self, query: str, page: int, timeout: float) -> list:
        # EZTV 只索引英文剧集标题；中文先走翻译桥，翻译失败就返回空，
        # 绝不把"最新剧集流"当作中文查询的结果（会造成满屏无关内容）。
        q = query.strip()
        if any("\u4e00" <= ch <= "\u9fff" for ch in q):
            try:
                from .. import zh2en
                q = zh2en.translate_zh2en(q, timeout=min(5.0, timeout)) or ""
            except Exception:
                q = ""
        tokens = _TOKEN.findall(q.lower())
        if not tokens:
            return []
        url = _API + "?" + urllib.parse.urlencode({"limit": 50, "page": page})
        try:
            data = json.loads(self._get(url, timeout))
        except (ValueError, OSError):
            return []
        return parse_rows(data, tokens)

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        return self._fetch(q, 1, timeout)

    def search_more(self, query: str, page: int = 1, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        return self._fetch(q, max(2, page), timeout)
