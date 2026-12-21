"""网页正文抓取与离线阅读（v3.0 阶段4 P1）。

纯标准库实现：HTMLParser 提取主要文本块 + 标题，去掉 script/style/nav 等噪声；
正文存 SQLite，断网可重读。不引入 BeautifulSoup 等第三方依赖。
"""
from __future__ import annotations

import hashlib
import re
import time
from html.parser import HTMLParser

from .sources.base import SearchSource


class _ArticleParser(HTMLParser):
    """轻量正文提取：收集 title / 段落文本，跳过 script/style/nav/header/footer。"""

    SKIP = {"script", "style", "nav", "header", "footer", "noscript", "svg", "iframe"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self._skip_depth = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag in ("p", "br", "div", "article", "h1", "h2", "h3", "li"):
            self.text_parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._skip_depth:
            return
        text = (data or "").strip()
        if not text:
            return
        if self._in_title:
            self.title_parts.append(text)
        else:
            self.text_parts.append(text)

    def result(self) -> tuple[str, str]:
        title = " ".join(self.title_parts).strip()[:200]
        text = "".join(self.text_parts)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        return title, text


def fetch_article(url: str, timeout: float = 15.0) -> dict | None:
    """抓取 URL 并提取正文。返回 {title,text,url,content_hash} 或 None。"""
    if not url.startswith(("http://", "https://")):
        return None
    try:
        html = SearchSource._http_get(url, timeout)
    except Exception:
        return None
    parser = _ArticleParser()
    try:
        parser.feed(html)
    except Exception:
        return None
    title, text = parser.result()
    if not text or len(text) < 40:
        return None
    return {
        "url": url,
        "title": title or url,
        "text": text,
        "content_hash": hashlib.sha1(url.encode("utf-8")).hexdigest(),
        "fetched_at": int(time.time()),
    }
