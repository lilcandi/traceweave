"""源健康检查：内置源探测 + 候选站点存活监控（UI 与 CLI 共用）。"""
from __future__ import annotations

import re

from .sources.base import SearchSource

# 候选/竞品站点存活监控（非内置源，仅探测可达性）
EXTRA_CANDIDATES = [
    ("磁力蜘蛛", "https://btmovi.icu/"),
    ("BTSOW.icu", "https://btsow.icu/"),
    ("BT蚂蚁导航", "https://btmayi.cc/"),
]

# 浏览器打开清单：{q} 会被替换为 URL 编码后的当前关键词；空模板=仅打开首页
BROWSER_SITES = [
    ("无极磁链", "https://0cili.org", "https://0cili.org/search?q={q}"),
    ("海盗湾", "https://thepiratebay.org", "https://thepiratebay.org/search.php?q={q}"),
    ("Nyaa", "https://nyaa.si", "https://nyaa.si/?q={q}"),
    ("動漫花園", "https://share.dmhy.org", "https://share.dmhy.org/topics/list?keyword={q}"),
    ("Bitsearch", "https://bitsearch.to", "https://bitsearch.to/search?q={q}"),
    ("黑马磁力", "https://heimabo.top", "https://heimabo.top/search?keyword={q}"),
    ("SkrBT", "https://skrbtso.top", "https://skrbtso.top/search?keyword={q}"),
    ("BTSOW", "https://btsow.com", "https://btsow.com/search/{q}"),
    ("磁力蜘蛛", "https://btmovi.icu", ""),
    ("BT蚂蚁导航", "https://btmayi.cc", "https://btmayi.cc/?s={q}"),
    ("JavDB(番号搜索)", "https://javdb.com", "https://javdb.com/search?q={q}&f=all"),
]


# 各内置源的网页搜索 URL 模板（状态栏点击直通网站用）；{q}=URL 编码后的关键词
SEARCH_URLS = {
    "apibay": "https://thepiratebay.org/search.php?q={q}",
    "0cili": "https://0cili.org/search?q={q}",
    "heimabo": "https://heimabo.top/search?keyword={q}",
    "nyaa": "https://nyaa.si/?q={q}",
    "dmhy": "https://share.dmhy.org/topics/list?keyword={q}",
    "bitsearch": "https://bitsearch.to/search?q={q}",
    "btsow": "https://btsow.live/search/{q}",
    "btmovi": "https://btmovi.cyou/search?keyword={q}",
    "heimacili": "https://heimacili.org/search?keyword={q}",
}

# 三态语义：ok=直连可通（绿） proxy=需代理（黄） fail=不通（红）
STATE_OK = "ok"
STATE_PROXY = "proxy"
STATE_FAIL = "fail"


def proxy_alive(proxy: str, timeout: float = 1.5) -> bool:
    """快速判断本地代理端口是否在监听（不做 HTTP，只测 TCP 连通）。"""
    import socket
    from urllib.parse import urlparse
    p = (proxy or "").strip()
    if not p:
        return False
    try:
        u = urlparse(p if "://" in p else "http://" + p)
        host, port = u.hostname or "127.0.0.1", u.port or 7890
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def check_source(src: SearchSource, proxy: str = "",
                 timeout: float = 7.0, prefer_proxy: bool = False) -> tuple[str, str]:
    """判定单个源的连通性 → (状态, 详情)。

    默认先试直连；直连不通且有**可用**代理时再试代理，据此区分"绿/黄/红"。
    prefer_proxy=True（已知 need_proxy 的源）：直接走代理探测，不白等直连超时。
    用显式 proxy 参数探测，不改全局代理（不干扰正在进行的搜索）。
    代理端口未监听时不再逐个源空试，直接给出"代理未运行"的原因。
    """
    p = (proxy or "").strip()
    if not prefer_proxy:
        ok, status, detail = src.probe(timeout, proxy="")
        if ok:
            return STATE_OK, f"{status} 直连 {detail}"
    else:
        detail = "已知需代理，跳过直连探测"
        if not p:
            return STATE_FAIL, f"需代理但未配置代理"
    direct_err = detail

    if not p:
        return STATE_FAIL, f"直连失败: {direct_err}（未配置代理）"
    if not proxy_alive(p):
        return STATE_FAIL, f"直连失败: {direct_err}｜代理未运行（{p} 端口未监听）"
    ok2, status2, detail2 = src.probe(timeout, proxy=p)
    if ok2:
        note = "" if prefer_proxy else f"（直连失败: {direct_err}）"
        return STATE_PROXY, f"{status2} 需代理 {detail2}{note}"
    return STATE_FAIL, f"直连与代理均失败（代理 {p} 已运行）"


def probe_source(src: SearchSource, timeout: float = 10.0) -> tuple:
    """探测单个内置源 → (name, 可达, 状态, 详情)。"""
    ok, status, detail = src.probe(timeout)
    return src.name, ok, status, detail


def probe_extra(name: str, url: str, timeout: float = 10.0) -> tuple:
    """探测候选站点可达性 → (name, 可达, 状态, 详情)。"""
    import time as _t
    t0 = _t.monotonic()
    try:
        html = SearchSource._http_get(url, timeout)
    except Exception as e:
        return name, False, "❌ 不可达", type(e).__name__
    ms = int((_t.monotonic() - t0) * 1000)
    title = re.search(r"<title>([^<]{0,30})", html)
    if "Just a moment" in html:
        return name, True, "⚠ CF盾", f"{ms}ms"
    if 'name="rdata"' in html or "网址安全中心" in html:
        return name, True, "⚠ JS挑战", f"{ms}ms"
    return name, True, "✅ 可达", f"{ms}ms | {title.group(1) if title else ''}"
