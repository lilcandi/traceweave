"""Bitsearch HTML 数据源（.eu / .to 双镜像）。

站点卡片结构（实测）：
  标题          <h3><a ...>The Wandering Earth II (2023) ...</a></h3>
  分类/大小/日期 <i class="fas fa-file"> Movies <i class="fas fa-download"> 3.2 GB
                <i class="fas fa-calendar"> 11/8/2023
  热度          seeders 237 / leechers 417 / downloads 4013
  下载/哈希      /download/torrent/{40位hash}?title=...

按"卡片块"切分后逐块解析，避免跨卡片串数据。
"""
from __future__ import annotations

import html
import re
import time
import urllib.parse

from .base import SearchResult, SearchSource, parse_size

_MIRRORS = ("https://bitsearch.eu", "https://bitsearch.to")

# 卡片锚点：下载链接（含 40 位 infohash；?title= 参数可能被站点去掉，标题另有 h3 兜底）
_ANCHOR = re.compile(r'href="/download/torrent/([0-9a-fA-F]{40})(?:\?title=([^"]+))?"')
_H3_RE = re.compile(r"<h3[^>]*>\s*<a[^>]*>(.*?)</a>", re.S)
_SIZE_RE = re.compile(r"fa-download[^>]*>\s*</i>\s*<span>([^<]+)</span>")
_DATE_RE = re.compile(r"fa-calendar[^>]*>\s*</i>\s*<span>([^<]+)</span>")
_CAT_RE = re.compile(r"fa-file[^>]*>\s*</i>\s*<span>([^<]+)</span>")
_SEED_RE = re.compile(r'font-medium">(\d+)</span>\s*<span>seeders</span>')
_LEECH_RE = re.compile(r'font-medium">(\d+)</span>\s*<span>leechers</span>')


def parse_date(text: str) -> int | None:
    """11/8/2023 → unix 时间戳（站点用 M/D/YYYY）。"""
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", (text or "").strip())
    if not m:
        return None
    month, day, year = (int(x) for x in m.groups())
    try:
        return int(time.mktime((year, month, day, 0, 0, 0, 0, 0, -1)))
    except (ValueError, OverflowError):
        return None


def parse_cards(page: str) -> list:
    """按卡片切分页面并解析完整字段（大小/做种/日期/分类）。"""
    page = html.unescape(page or "")
    anchors = list(_ANCHOR.finditer(page))
    out: list[SearchResult] = []
    seen: set[str] = set()
    for idx, m in enumerate(anchors):
        ih = m.group(1).lower()
        if ih in seen:
            continue
        seen.add(ih)
        raw_title = m.group(2)
        title = (html.unescape(urllib.parse.unquote(raw_title)).strip()
                 if raw_title else "")
        if not title:
            # 站点若去掉 ?title= 参数：从本卡片头部 h3 链接兜底取标题
            nxt = anchors[idx + 1].start() if idx + 1 < len(anchors) else len(page)
            hm = _H3_RE.search(page, m.end(), min(m.end() + 4000, nxt))
            if hm:
                title = re.sub(r"\s+", " ", html.unescape(hm.group(1))).strip()
        # 本卡片正文：上一个锚点结束 ~ 本锚点开始（首张卡向前多取一段）
        start = anchors[idx - 1].end() if idx > 0 else max(0, m.start() - 4000)
        block = page[start:m.start()]
        size_m = _SIZE_RE.search(block)
        date_m = _DATE_RE.search(block)
        seed_m = _SEED_RE.search(block)
        leech_m = _LEECH_RE.search(block)
        cat_m = _CAT_RE.search(block)
        out.append(SearchResult(
            ih,
            title,
            parse_size(size_m.group(1)) if size_m else 0,
            int(seed_m.group(1)) if seed_m else None,
            parse_date(date_m.group(1)) if date_m else None,
            source="bitsearch",
            leechers=int(leech_m.group(1)) if leech_m else None,
            category=(cat_m.group(1).strip() if cat_m else ""),
        ))
        if len(out) >= 100:
            break
    return out


class BitsearchSource(SearchSource):
    id = "bitsearch"
    name = "Bitsearch"
    enabled_by_default = True
    site_url = "https://bitsearch.eu"
    probe_url = "https://bitsearch.eu/search?q=test"
    probe_marker = "Bitsearch"
    # 实测 &page=N 真实翻页：每页 20 条全新结果，第 15 页仍有效（零重叠）
    supports_more = True
    initial_pages = 1
    more_rounds = 10

    def search(self, query: str, timeout: float = 12.0) -> list:
        return self._fetch(query, page=1, timeout=timeout)

    def search_more(self, query: str, page: int = 2, timeout: float = 12.0) -> list:
        """继续搜索：抓取指定页码的增量结果（站点支持深层分页）。"""
        return self._fetch(query, page=max(2, page), timeout=timeout)

    def _fetch(self, query: str, page: int, timeout: float) -> list:
        q = query.strip()
        if not q:
            return []
        for mirror in _MIRRORS:
            params = {"q": q}
            if page > 1:
                params["page"] = str(page)
            url = mirror + "/search?" + urllib.parse.urlencode(params)
            try:
                html_text = self._http_get(url, timeout)
            except Exception:
                continue
            out = parse_cards(html_text)
            if out:
                return out
        return []
