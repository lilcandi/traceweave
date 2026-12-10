"""JavDB 源适配器：番号搜索 + 每日热榜 + 每日新片 + 详情磁力/预览图/评论。

全部请求走全局代理配置（javdb.com 被墙）。
"""
from __future__ import annotations

import re
import urllib.parse

from .sources.base import SearchSource

_BASE = "https://javdb.com"
_TAG = re.compile(r"<[^>]+>")


def fetch_image(url: str, timeout: float = 15.0) -> bytes | None:
    """抓取封面/预览图：urllib 失败时回退 curl_cffi（jdbstatic CDN
    会掐非浏览器 TLS 指纹的握手），全程走全局代理。"""
    try:
        return SearchSource.http_get_bytes(url, timeout)
    except Exception:
        pass
    try:
        from . import config
        from curl_cffi import requests as creq
        proxies = {}
        p = (config.load().get("proxy") or "").strip()
        if p:
            proxies = {"http": p, "https": p}
        r = creq.get(url, impersonate="chrome", timeout=timeout, proxies=proxies)
        if r.status_code == 200:
            return r.content
    except Exception:
        pass
    return None


def _clean(fragment: str) -> str:
    return re.sub(r"\s+", " ", _TAG.sub("", fragment)).strip()


def _abs(url: str) -> str:
    if url.startswith("http"):
        return url
    return _BASE + (url if url.startswith("/") else "/" + url)


def _parse_tiles(html: str, limit: int = 30) -> list[dict]:
    """电影磁贴（搜索/热榜/新片共用结构）→ [{v_url, code, title, cover}]"""
    out: list[dict] = []
    seen: set[str] = set()
    for m in re.finditer(
            r'href="(/v/[A-Za-z0-9]+)"[^>]*title="([^"]*)"[^>]*>'
            r'.*?<img[^>]*src="([^"]+)"[^>]*/?>'
            r'.*?<div class="video-title"><strong>([^<]*)</strong>(.*?)</div>',
            html, re.S):
        v_path, title_attr, cover, code, rest = m.groups()
        if v_path in seen:
            continue
        seen.add(v_path)
        title = _clean(title_attr or f"{code} {rest}")
        out.append({
            "v_url": _abs(v_path),
            "code": _clean(code),
            "title": title[:120],
            "cover": _abs(cover) if cover else "",
        })
        if len(out) >= limit:
            break
    return out


def search(query: str, timeout: float = 15.0) -> list[dict]:
    """番号/关键词搜索。"""
    q = query.strip()
    if not q:
        return []
    html = SearchSource._http_get(
        f"{_BASE}/search?q={urllib.parse.quote(q)}&f=all", timeout)
    return _parse_tiles(html)


def ranking(period: str = "daily", kind: str = "censored",
            timeout: float = 15.0) -> list[dict]:
    """每日热榜：/rankings/movies?p=daily&t=censored|uncensored"""
    html = SearchSource._http_get(
        f"{_BASE}/rankings/movies?p={period}&t={kind}", timeout)
    return _parse_tiles(html)


def new_releases(kind: str = "", timeout: float = 15.0) -> list[dict]:
    """每日新片：首页最新影片列表；kind 可选 censored/uncensored。"""
    url = f"{_BASE}/?t={kind}" if kind else f"{_BASE}/"
    html = SearchSource._http_get(url, timeout)
    return _parse_tiles(html)


def detail(v_url: str, timeout: float = 15.0) -> dict:
    """详情页（直连/代理 HTTP）→ 解析。"""
    html = SearchSource._http_get(_abs(v_url), timeout)
    return parse_detail(html, v_url)


def detail_via_session(v_url: str, timeout: float = 30.0) -> dict:
    """经持久化登录会话抓取详情（可见登录后内容：磁力/评论）。"""
    from . import headless
    html = headless.session_get_html(_abs(v_url), timeout)
    d = parse_detail(html, v_url)
    if not d["comments"]:
        d["comments"] = fetch_comments(v_url, timeout)
    return d


def fetch_comments(v_url: str, timeout: float = 30.0) -> list[str]:
    """短评是懒加载的，不在详情页静态 HTML 里。

    详情页只有空的 `<div id="reviews" style="display:none">`，
    真实内容在 fragment 端点 `/v/{code}/reviews/lastest`（实测 5.2KB 真短评）。
    仅经会话抓取——该端点需要登录态。
    """
    from . import headless
    code = _abs(v_url).rstrip("/").split("/")[-1]
    if not code:
        return []
    try:
        html = headless.session_get_html(
            f"https://javdb.com/v/{code}/reviews/lastest", timeout)
    except Exception:
        return []
    out: list[str] = []
    # 每条短评是一个 <dt class="review-item">，正文在内部 <div class="content"><p>…</p>
    for item in re.split(r'<dt class="review-item"', html)[1:]:
        m = re.search(r'<div class="content">(.*?)</div>', item, re.S)
        if not m:
            continue
        text = _clean(m.group(1))
        if not text or len(text) <= 5 or text in out:
            continue
        likes = re.search(r'class="likes-count">(\d+)<', item)
        date = re.search(r'<span class="time">([^<]+)</span>', item)
        prefix = " ".join(x for x in (
            f"[{date.group(1)}]" if date else "",
            f"({likes.group(1)}赞)" if likes else "",
        ) if x)
        out.append((f"{prefix} {text}" if prefix else text)[:200])
        if len(out) >= 20:
            break
    return out


def parse_detail(html: str, v_url: str) -> dict:
    title_m = re.search(r'<h2[^>]*class="[^"]*title[^"]*"[^>]*>(.*?)</h2>', html, re.S)
    # 海报：class 与 src 的先后顺序不固定（实测页面是 <img src=… class="video-cover">），
    # 所以按标签整体匹配后再取 src，不能假定 class 在前。
    cover_m = None
    for tag in re.findall(r'<img[^>]*>', html):
        if "video-cover" in tag:
            sm = re.search(r'src="([^"]+)"', tag)
            if sm and "logo" not in sm.group(1):
                cover_m = sm
                break
    info_lines = re.findall(r"<strong>([^<]+)</strong>\s*([^<]+)", html)
    info = " | ".join(f"{k.strip()} {v.strip()}" for k, v in info_lines[:6])

    # 磁力行 = class="item odd/even" 块；按块切分解析，天然容错
    magnets: list[dict] = []
    for chunk in re.split(r'<div class="item[\s"]', html)[1:]:
        if "magnet:?xt=urn:btih:" not in chunk:
            continue
        size_m = re.search(r'data-size="(\d+)"', chunk)
        date_m = re.search(r'data-date="(\d+)"', chunk)
        link_m = re.search(r'href="(magnet:\?xt=urn:btih:[^"]+)"', chunk)
        name_m = re.search(r'<span class="name">(.*?)</span>', chunk, re.S)
        if not link_m:
            continue
        tags = [t.strip() for t in
                re.findall(r'<span class="tag[^"]*">([^<]+)</span>', chunk) if t.strip()]
        magnets.append({
            "link": link_m.group(1).replace("&amp;", "&"),
            "name": _clean(name_m.group(1))[:80] if name_m else "",
            "size_mb": int(size_m.group(1)) if size_m else 0,
            "date": date_m.group(1) if date_m else "",
            "tags": tags[:4],
        })
        if len(magnets) >= 20:
            break

    # 预览图：tile-item 大图 + thumbs 缩略图
    previews: list[dict] = []
    pm = re.search(r'preview-images(.*?)(?:</section>|class="review-comment|id="comments)',
                   html, re.S)
    seg = pm.group(1) if pm else ""
    for m in re.finditer(r'<a class="tile-item"[^>]*href="([^"]+)"[^>]*>\s*'
                         r'<img[^>]*src="([^"]+)"', seg, re.S):
        previews.append({"big": _abs(m.group(1)), "thumb": _abs(m.group(2))})
    if not previews:  # 兜底：区块内散置的 screenshots 大图
        for u in re.findall(r'(https://c\d\.jdbstatic\.com/screenshots/[^"\s]+)', seg)[:12]:
            previews.append({"big": u, "thumb": u})

    # 评论：宽容解析（游客不可见时为空）
    comments: list[str] = []
    for m in re.finditer(r'class="review-comment[^"]*"[^>]*>(.{20,500}?)</div>', html, re.S):
        text = _clean(m.group(1))
        if text and text not in comments:
            comments.append(text[:200])
        if len(comments) >= 20:
            break

    return {
        "title": _clean(title_m.group(1)) if title_m else "",
        "cover": _abs(cover_m.group(1)) if cover_m else "",
        "info": info,
        "magnets": magnets,
        "previews": previews,
        "comments": comments,
    }
