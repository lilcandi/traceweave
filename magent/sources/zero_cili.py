"""无极磁链（ØMagnet / 0cili）数据源：同引擎多镜像域轮换。

列表页为服务端渲染表格（result-title/result-meta），但不含 infohash，
磁力在 /!xxxx 详情页——两段式：并发抓取前若干详情页补全磁力。
heimabo.top 等站点启用了 reCAPTCHA 挑战，无法自动化检索，故未收录。
"""
from __future__ import annotations

import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from ..magnet import parse as parse_magnet
from .base import SearchResult, SearchSource, parse_size

DOMAINS = ("https://0cili.org", "https://0cili.com", "https://cili.uk", "https://wuji.me")

_ROW = re.compile(
    r'<tr>\s*<td class="result-title"><a href="(/![A-Za-z0-9]{3,12})"[^>]*>(.*?)</a></td>\s*'
    r'<td class="result-meta"><div>([^<]+)</div><div class="result-date">([^<]+)</div></td>',
    re.S)
_MAGNET = re.compile(r"magnet:\?xt=urn:btih:([0-9a-zA-Z]{32,60})")
_TAG = re.compile(r"<[^>]+>")
_MAX_DETAILS = 30
_DETAIL_WORKERS = 12
# 实测：0cili 忽略 &p= 翻页参数（各页内容相同），故不按页抓取；
# "继续搜索"改为换英文译名再搜一轮（其索引含大量英文标题资源）。


def parse_rows(html: str) -> list[dict]:
    """列表页 → [{detail路径, title, size, date}]；无结果返回 []。"""
    out = []
    for m in _ROW.finditer(html or ""):
        href, inner, size, date = m.group(1), m.group(2), m.group(3), m.group(4)
        title = re.sub(r"\s+", " ", _TAG.sub("", inner)).strip()
        if not title:
            continue
        out.append({
            "path": href,
            "title": title,
            "size": parse_size(size),
            "date": date.strip(),
        })
    return out


def date_to_ts(text: str) -> int | None:
    try:
        return int(time.mktime(time.strptime(text.strip(), "%Y-%m-%d")))
    except (ValueError, OverflowError):
        return None


def extract_infohash_from_detail(html: str) -> str | None:
    """详情页磁力 → 统一 40 位小写 hex（base32/bleeding 边缘由 parse 归一化）。"""
    m = _MAGNET.search(html or "")
    if not m:
        return None
    parsed = parse_magnet(f"magnet:?xt=urn:btih:{m.group(1)}")
    return parsed["infohash"] if parsed else None


class WujiSource(SearchSource):
    id = "0cili"
    name = "无极磁链"
    enabled_by_default = True
    need_proxy = False  # S-6: README 实测结论——不挂代理可直连
    domains = DOMAINS
    probe_url = "https://0cili.org/search?q=test"
    probe_marker = "result-title"
    site_url = "https://0cili.org"
    supports_more = True   # 支持"继续搜索"扩展轮
    initial_pages = 1      # 常规搜索消耗的"轮次"数
    more_rounds = 1        # 继续搜索可提供的扩展轮数
    # 两段式：列表 + 最多 30 个详情页（12 线程）；镜像被墙时会逐个超时
    search_budget = 35.0

    def search(self, query: str, timeout: float = 12.0) -> list:
        return self._search_from(query, timeout)

    def search_more(self, query: str, page: int = 0, timeout: float = 12.0) -> list:
        """继续搜索：换英文译名再搜一轮（0cili 索引含大量英文标题资源）。"""
        from .. import zh2en
        translated = zh2en.translate_zh2en(query, timeout=5.0)
        if not translated or translated.strip().lower() == query.strip().lower():
            return []
        return self._search_from(translated, timeout)

    def _search_from(self, query: str, timeout: float) -> list:
        q = query.strip()
        if not q:
            return []
        for dom in self.domains:
            rows = self._collect_rows(dom, q, timeout)
            if not rows:
                continue
            return self._fetch_details(dom, rows, timeout)
        return []

    def _collect_rows(self, dom: str, q: str, timeout: float) -> list:
        """收集一页候选行（按详情路径去重）；整站不可达返回 []。"""
        try:
            page_rows = self._parse_rows(
                self._http_get(
                    f"{dom}/search?q={urllib.parse.quote(q, safe='')}", timeout))
        except Exception:
            return []
        rows: list[dict] = []
        seen: set[str] = set()
        for r in page_rows:
            if r["path"] in seen:
                continue
            seen.add(r["path"])
            rows.append(r)
        return rows

    def _parse_rows(self, html: str) -> list[dict]:
        return parse_rows(html)

    def _fetch_details(self, dom: str, rows: list[dict], timeout: float) -> list:
        """并发抓详情页取磁力；详情失败的条目直接丢弃。"""
        rows = rows[:_MAX_DETAILS]
        with ThreadPoolExecutor(max_workers=_DETAIL_WORKERS,
                                thread_name_prefix="0cili-detail") as pool:
            futures = {
                row["path"]: pool.submit(self._detail_infohash, dom, row["path"], timeout)
                for row in rows
            }
            out: dict[str, SearchResult] = {}
            for row in rows:
                try:
                    ih = futures[row["path"]].result()
                except Exception:
                    continue
                if not ih or ih in out:
                    continue
                out[ih] = SearchResult(
                    ih,
                    row["title"],
                    row["size"],
                    None,
                    date_to_ts(row["date"]),
                    source=self.id,
                    detail=dom + row["path"],
                )
            return list(out.values())

    def _detail_infohash(self, dom: str, path: str, timeout: float) -> str | None:
        page = self._http_get(dom + path, timeout)
        return extract_infohash_from_detail(page)
