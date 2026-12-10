"""轮换域名型中文磁力站（老王磁力 / SkrBT 等共用机制）。

站点流程：入口域 /search 会 302 到"网址安全中心"挑战页，页内
<meta name="rdata" content="..."> 是反转 base64 的 JSON，含当前可用
域名列表（mode=obfuscation）。适配器解码后逐个尝试直连结果页。
结果页结构随站点改版可能变化，这里用宽松解析（40hex + 锚文本 + 体积）。
"""
from __future__ import annotations

import base64
import html as html_mod
import json
import re
import urllib.parse

from .base import SearchResult, SearchSource, extract_infohash, parse_size

_ANCHOR = re.compile(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
_RDATA = re.compile(r'name="rdata" content="([^"]+)"')
_TAG = re.compile(r"<[^>]+>")


def _clean_text(fragment: str) -> str:
    return re.sub(r"\s+", " ", _TAG.sub("", fragment)).strip()


def parse_result_links(html: str, source_id: str, limit: int = 60) -> list:
    """宽松解析：从所有 <a> 的 href 中提取 40 位 infohash，
    标题取锚文本或 title 属性，体积从锚文本/链接上下文里正则抓取。"""
    out: dict[str, dict] = {}
    for m in _ANCHOR.finditer(html or ""):
        href, inner = m.group(1), m.group(2)
        ih = extract_infohash(urllib.parse.unquote(href)) or extract_infohash(inner)
        if not ih or ih in out:
            continue
        title_attr = re.search(r'title="([^"]+)"', m.group(0))
        title = html_mod.unescape(title_attr.group(1)) if title_attr else html_mod.unescape(_clean_text(inner))
        # 体积优先取锚点之后一段；没有再回退锚点之前（两种布局都有可能）
        size = (parse_size(html[m.start():m.start() + 600])
                or parse_size(html[max(0, m.start() - 300):m.start()]))
        out[ih] = SearchResult(ih, title, size, None, None, source=source_id)
        if len(out) >= limit:
            break
    return list(out.values())


class RotatingSiteSource(SearchSource):
    entry: str = ""          # 入口域（会 302 到挑战页）
    fallback_domains: tuple = ()  # 手工兜底域名（可选）
    probe_url: str = ""      # 健康检查地址（默认入口域搜索页）
    probe_marker: str = ""   # 结果页标记

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        if cls.entry and not cls.probe_url:
            cls.probe_url = f"{cls.entry}/search?keyword=test"

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        from .. import sources
        if sources.RUNTIME.get("headless"):
            results = self._headless_search(q, timeout)
            if results:
                return results
        domains = self._resolve_domains(timeout) or list(self.fallback_domains)
        path = f"/search?keyword={urllib.parse.quote(q, safe='')}"
        for dom in domains[:5]:
            try:
                page = self._http_get(dom.rstrip("/") + path, timeout)
            except Exception:
                continue
            results = parse_result_links(page, self.id)
            if results:
                return results
        return []

    def _headless_search(self, q: str, timeout: float) -> list:
        """无头浏览器：真实渲染入口页，JS 挑战自动通过后解析结果 DOM。"""
        from .. import headless
        try:
            html = headless.get_html(
                f"{self.entry}/search?keyword={urllib.parse.quote(q, safe='')}",
                timeout=timeout + 15)
        except Exception:
            return []
        return parse_result_links(html, self.id)

    def _resolve_domains(self, timeout: float) -> list:
        try:
            challenge = self._http_get(f"{self.entry}/search?keyword=magnet", timeout)
        except Exception:
            return []
        m = _RDATA.search(challenge)
        if not m:
            return []
        try:
            cfg = json.loads(base64.b64decode(m.group(1)[::-1]).decode("utf-8", "replace"))
            return [u for u in cfg.get("urls", []) if isinstance(u, str) and u.startswith("http")]
        except (ValueError, TypeError):
            return []


class LaowangSource(RotatingSiteSource):
    id = "laowang"
    name = "老王磁力"
    entry = "https://laowangso.top"
    fallback_domains = ("https://laowangzo.cc", "https://laowangvc.top",
                        "https://laowangux.top", "https://laowangvz.top")


class SkrbtSource(RotatingSiteSource):
    id = "skrbt"
    name = "SkrBT"
    entry = "https://skrbtso.top"
    fallback_domains = ("https://skrbtao.cc", "https://skrbtpv.top",
                        "https://skrbtvz.top", "https://skrbtsu.top")
