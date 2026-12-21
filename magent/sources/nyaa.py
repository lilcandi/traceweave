"""Nyaa（nyaa.si）RSS 源：日系/动漫资源为主，索引含大量中英日标题。

本源最省事：RSS 的 <nyaa:infoHash> 直接给出 infohash，**无需再抓详情页**
（对比 0cili 必须两段式抓详情）。实测挂代理可达，"one piece" 75 条。
成人分站 sukebei.nyaa.si 是另一套接口，未接入。
"""
from __future__ import annotations

import re
import urllib.parse

from .base import SearchResult, SearchSource, parse_rfc822, parse_size, to_int

_ITEM = re.compile(r"<item>(.*?)</item>", re.S)


def _tag(block: str, name: str) -> str:
    m = re.search(rf"<{name}>(.*?)</{name}>", block, re.S)
    return m.group(1).strip() if m else ""


class NyaaSource(SearchSource):
    id = "nyaa"
    name = "Nyaa (动漫)"
    enabled_by_default = True
    need_proxy = True  # S-6: README 实测结论——不挂代理连不通
    probe_url = "https://nyaa.si/?page=rss&q=test"
    probe_marker = "<rss"
    site_url = "https://nyaa.si"
    MIRRORS = ("https://nyaa.si", "https://nyaa.net")  # .net 直连偶发可用，竞速兜底

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        from .base import race_mirrors
        qs = urllib.parse.urlencode({"q": q})
        return race_mirrors(
            self.MIRRORS,
            lambda m: self._parse_rss(self._http_get(f"{m}/?page=rss&{qs}", timeout)),
            timeout)

    def _parse_rss(self, txt: str) -> list:
        out = []
        for block in _ITEM.findall(txt or ""):
            ih = _tag(block, "nyaa:infoHash").lower()
            if len(ih) != 40:
                continue
            out.append(SearchResult(
                ih,
                _tag(block, "title"),
                parse_size(_tag(block, "nyaa:size")),
                to_int(_tag(block, "nyaa:seeders")),
                parse_rfc822(_tag(block, "pubDate")),
                source=self.id,
            ))
            if len(out) >= 100:
                break
        return out
