"""字幕搜索：SubHD / 射手网(伪) assrt / SubtitleCat 三站适配。

能力分级：
- SubHD / assrt：搜索与解析自动化（中文字幕质量最高），但下载需登录/JS，
  只提供详情页 URL 供浏览器打开；
- SubtitleCat：全链路自动化，详情页内含多语言直链 .srt，可直接下载；
  中文查询自动经翻译桥转英文检索。
"""
from __future__ import annotations

import re
import urllib.parse

from . import zh2en
from .sources.base import SearchSource

_TAG = re.compile(r"<[^>]+>")


class SubtitleResult(dict):
    """site/title/lang/detail/srt(None=需浏览器下载)。"""

    def __init__(self, site: str, title: str, lang: str, detail: str,
                 srt: str | None = None, **extra):
        super().__init__(site=site, title=title, lang=lang,
                         detail=detail, srt=srt, **extra)


def _clean(fragment: str) -> str:
    return re.sub(r"\s+", " ", _TAG.sub("", fragment)).strip()


class _Base(SearchSource):
    # 复用搜索源的 HTTP 工具（UA/重试/超时）

    def search(self, query: str, timeout: float = 12.0) -> list:
        raise NotImplementedError


class SubhdSource(_Base):
    id = "subhd"
    name = "SubHD"

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        html = self._http_get(f"https://subhd.tv/search/{urllib.parse.quote(q, safe='')}", timeout)
        m = re.search(r"搜索结果(.*)", html, re.S)
        seg = m.group(1) if m else html
        out: list[SubtitleResult] = []
        seen: set[str] = set()
        # 结果块：详情链接 /a/{code} + 标题/描述 + 语言徽章
        for m2 in re.finditer(r"href='/a/([A-Za-z0-9]+)'[^>]*>(.*?)</a>(.{0,600})", seg, re.S):
            code, title_frag, tail = m2.group(1), m2.group(2), m2.group(3)
            title = _clean(title_frag)
            if not title or code in seen:
                continue
            seen.add(code)
            desc_m = re.search(r'class=[\'"]view-text[^>]*>\s*<a[^>]*>(.*?)</a>', tail, re.S)
            desc = _clean(desc_m.group(1)) if desc_m else ""
            lang_m = re.search(r"(简体&英|简体|繁體|繁体|双语|English|日本語|繁英|简英)", tail)
            lang = lang_m.group(1) if lang_m else ""
            if desc and desc != title:
                title = f"{title} — {desc}"[:90]
            out.append(SubtitleResult(self.id, title, lang,
                                      f"https://subhd.tv/a/{code}"))
            if len(out) >= 25:
                break
        return out


class AssrtSource(_Base):
    id = "assrt"
    name = "射手网(伪)"

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        html = self._http_get(
            f"https://assrt.net/sub/?searchword={urllib.parse.quote(q)}", timeout)
        out: list[SubtitleResult] = []
        seen: set[str] = set()
        # 结果行：href="/xml/sub/{cat}/{id}.xml" 在前、title 属性可能在其后，
        # 标题取锚文本（含高亮 span），语言标记在行内尾部
        for m in re.finditer(r'href="/xml/sub/\d+/(\d+)\.xml"[^>]*>(.*?)</a>(.{0,500})',
                             html, re.S):
            sid, inner, tail = m.group(1), m.group(2), m.group(3)
            if sid in seen:
                continue
            seen.add(sid)
            title = _clean(inner) or "（无标题）"
            lang_m = re.search(r"(双语|简体|繁體|繁体|英字|English|中英)", title + tail)
            lang = lang_m.group(1) if lang_m else ""
            out.append(SubtitleResult(self.id, title, lang,
                                      f"https://assrt.net/sub/{sid}.html"))
            if len(out) >= 25:
                break
        return out


class SubtitleCatSource(_Base):
    id = "subtitlecat"
    name = "SubtitleCat"

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        # 站点仅索引英文标题，中文自动走翻译桥
        eff = zh2en.translate_zh2en(q, timeout=5.0) or q
        html = self._http_get(
            f"https://www.subtitlecat.com/index.php?search={urllib.parse.quote(eff)}",
            timeout)
        out: list[SubtitleResult] = []
        seen: set[str] = set()
        # 结果行 href 形如 "subs/1613/xxx.html"（无前导斜杠）
        for m in re.finditer(r'href="((?:https?://www\.subtitlecat\.com)?/?subs/[^"]+\.html)"'
                             r'[^>]*>([^<]{3,80})</a>', html):
            path, title = m.group(1), m.group(2)
            if path in seen:
                continue
            seen.add(path)
            if path.startswith("http"):
                url = path
            elif path.startswith("/"):
                url = "https://www.subtitlecat.com" + path
            else:
                url = "https://www.subtitlecat.com/" + path
            lang_m = re.search(r"(eng|en-[a-z]{2}|chs|cht)", title.lower())
            out.append(SubtitleResult(self.id, _clean(title),
                                      lang_m.group(1).upper() if lang_m else "SRT",
                                      url))
            if len(out) >= 30:
                break
        return out

    @staticmethod
    def pick_srt(detail_html: str) -> str | None:
        """详情页 → 优选 .srt 直链（中文优先，其次第一条）；路径做 URL 编码。"""
        links = re.findall(r'href="(/subs/[^"]+\.srt)"', detail_html)
        if not links:
            return None
        for ln in links:
            if "zh" in ln.lower() or "chs" in ln.lower():
                return ("https://www.subtitlecat.com"
                        + urllib.parse.quote(ln))
        return "https://www.subtitlecat.com" + urllib.parse.quote(links[0])


SOURCES = [SubhdSource(), AssrtSource(), SubtitleCatSource()]


def search_all(query: str, timeout: float = 12.0,
               enabled: dict | None = None) -> list:
    out: list[SubtitleResult] = []
    for s in SOURCES:
        if enabled and not enabled.get(s.id, True):
            continue
        try:
            out.extend(s.search(query, timeout))
        except Exception:
            continue  # 单站失败不拖累其它站
    return out
