"""動漫花園（share.dmhy.org）RSS 源：中文动漫 BT 站，中文关键词直出。

实测每条都带 <enclosure> 的 magnet（**base32** infohash），一次 500 条，
无需抓详情页；直连与代理都通。base32 交由 magnet.parse 归一化成 40 位 hex。
"""
from __future__ import annotations

import re
import urllib.parse

from ..magnet import parse as parse_magnet
from .base import SearchResult, SearchSource, parse_rfc822

_ITEM = re.compile(r"<item>(.*?)</item>", re.S)
_MAGNET = re.compile(r"urn:btih:([0-9a-zA-Z]{32,40})")
_DATE = re.compile(r"<pubDate>(.*?)</pubDate>", re.S)
_LINK = re.compile(r"<link>(.*?)</link>", re.S)


def _title(block: str) -> str:
    m = re.search(r"<title>(.*?)</title>", block, re.S)
    if not m:
        return ""
    t = m.group(1).strip()
    if t.startswith("<![CDATA["):
        t = t[9:]
    if t.endswith("]]>"):
        t = t[:-3]
    return t.strip()


class DmhySource(SearchSource):
    id = "dmhy"
    name = "動漫花園"
    enabled_by_default = True
    need_proxy = True  # S-6: README 实测结论——不挂代理连不通
    probe_url = "https://share.dmhy.org/topics/rss/rss.xml?keyword=test"
    probe_marker = "<rss"
    site_url = "https://share.dmhy.org"

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        url = ("https://share.dmhy.org/topics/rss/rss.xml?"
               + urllib.parse.urlencode({"keyword": q}))
        try:
            txt = self._http_get(url, timeout)
        except Exception:
            return []
        out = []
        for block in _ITEM.findall(txt or ""):
            m = _MAGNET.search(block)
            if not m:
                continue
            parsed = parse_magnet(f"magnet:?xt=urn:btih:{m.group(1)}")
            if not parsed:
                continue
            d = _DATE.search(block)
            l = _LINK.search(block)
            out.append(SearchResult(
                parsed["infohash"],
                _title(block),
                0,                       # RSS 的 enclosure length 恒为 1，不可信
                None,
                parse_rfc822(d.group(1)) if d else None,
                source=self.id,
                detail=l.group(1).strip() if l else "",
            ))
            if len(out) >= 100:
                break
        return out
