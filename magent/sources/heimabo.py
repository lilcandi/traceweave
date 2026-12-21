"""黑马磁力（heimabo.top）数据源：自建 JS 挑战协议求解 + 两段式取磁力。

站点链路（2026-10 逆向实测）：
1. 未通关会话访问 /search 会被 302 回首页，302 目标是自建挑战页
   /recaptcha/v4/challenge（challenge.min.js），通关协议纯 HTTP 可解：
   - 种 aywcUid cookie（随机10位 + "_" + yyyyMMddhhmmss，根域、10 年）
   - GET /anti/recaptcha/v4/gen?aywcUid=...  → {"errno":0, "token":...}
   - GET /anti/recaptcha/v4/verify?token=...&aywcUid=...&costtime=...
     → 种通关 cookie fct（costtime 需像真人 ≥2s，Referer=挑战页）
2. fct 长期有效（实测连续多次搜索不再触发挑战），会话存在本实例的 jar 里；
3. 列表页条目是 <ul class="list-unstyled"> 块；首块常为外链广告
   （title href 非 /detail/，按此过滤）；磁力不在列表页；
4. 详情链接 /detail/{令牌}/{id} 是**会话级**的——旧会话的链接会 302，
   必须同会话即取即用，且详情页"资源详情"面板直接给出 种子哈希：40位HEX；
5. 分页：/search?keyword=X&p=N（so-* 为排序/过滤隐藏域，默认 relevance/all）。
"""
from __future__ import annotations

import gzip
import http.cookiejar
import json
import random
import re
import string
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import base
from .base import SearchResult, SearchSource, parse_size

_TAG = re.compile(r"<[^>]+>")
_HASH = re.compile(r"种子哈希[：:]\s*([0-9a-fA-F]{40})")
_ROW_TITLE = re.compile(
    r'class="result-resource-title[^"]*"\s+href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_ROW_SIZE = re.compile(r"文件大小:&nbsp;<span[^>]*>([^<]+)</span>")
_ROW_COUNT = re.compile(r"文件数量:&nbsp;<span[^>]*>([^<]+)</span>")
_ROW_DATE = re.compile(r"收录时间:&nbsp;<span[^>]*>([^<]+)</span>")

_MAX_DETAILS = 10      # 每轮抓取的详情页数（列表每页 20 条，取前 10）
_SHELL_LEN = 10000     # 结果页 >10KB；被 302 回首页的壳只有 4.4KB


def parse_rows(html: str) -> list[dict]:
    """列表页 → [{path, title, size, added}]；外链广告块直接丢弃。"""
    out: list[dict] = []
    seen: set[str] = set()
    for block in re.split(r'<ul class="list-unstyled"', html or "")[1:]:
        m = _ROW_TITLE.search(block)
        if not m or not m.group(1).startswith("/detail/"):
            continue  # 广告（外链）/异常块
        path = m.group(1)
        if path in seen:
            continue
        seen.add(path)
        title = re.sub(r"\s+", " ", _TAG.sub("", m.group(2))).strip()
        if not title:
            continue
        date_s = _ROW_DATE.search(block)
        out.append({
            "path": path,
            "title": title[:120],
            "size": parse_size(_ROW_SIZE.search(block).group(1)) if _ROW_SIZE.search(block) else 0,
            "added": _parse_date(date_s.group(1)) if date_s else None,
        })
        if len(out) >= 20:
            break
    return out


def parse_date(text: str) -> int | None:
    return _parse_date(text)


def _parse_date(text: str) -> int | None:
    """'2019-02-14 23:07:02' / '2025-04-04T15:30:06' → unix 秒。"""
    try:
        return int(time.mktime(time.strptime(
            (text or "").strip().replace("T", " "), "%Y-%m-%d %H:%M:%S")))
    except (ValueError, OverflowError):
        return None


def parse_detail_hash(html: str) -> str | None:
    m = _HASH.search(html or "")
    return m.group(1).lower() if m else None


class HeimaSource(SearchSource):
    id = "heimabo"
    name = "黑马磁力"
    enabled_by_default = True
    need_proxy = False  # S-6: README 实测结论——不挂代理可直连
    site_url = "https://heimabo.top"
    probe_url = "https://heimabo.top/"
    probe_marker = "黑马磁力"
    supports_more = True
    initial_pages = 1
    more_rounds = 9  # 站点每关键词共 10 页（每页 10 条），继续搜索可翻完全部深度
    # 挑战+列表+串行抓 10 个详情页，实测单独搜一轮 17s；并发时会被拖得更久，
    # 故给足硬超时预算（内部细节截止 30s + 列表/挑战开销）
    search_budget = 45.0

    def __init__(self):
        super().__init__()
        self._jar = http.cookiejar.CookieJar()
        self._opener: urllib.request.OpenerDirector | None = None
        self._opener_proxy: str | None = object()  # 哨兵，保证首搜必建
        self._solved = False
        self._lock = threading.Lock()

    # ---------- 会话 ----------

    def _session(self) -> urllib.request.OpenerDirector:
        """带 cookie 的私有 opener；跟随全局代理（含死代理降级）。"""
        cur = None
        if base._PROXY:
            cur = next(iter(base._PROXY.values()))
            if not base._proxy_ok(cur):
                cur = ""  # 代理没开 → 直连（与 base 全局路径语义一致）
        if self._opener is None or self._opener_proxy != cur:
            self._opener = urllib.request.build_opener(
                urllib.request.HTTPCookieProcessor(self._jar),
                urllib.request.HTTPSHandler(context=base._CTX),
                urllib.request.ProxyHandler(
                    {"http": cur, "https": cur} if cur else {}))
            self._opener_proxy = cur
            self._solved = False  # 代理路径变了，旧会话视为失效
        return self._opener

    def _get(self, url: str, timeout: float, referer: str | None = None) -> str:
        headers = {"User-Agent": base.UA,
                   "Accept-Language": "zh-CN,zh;q=0.9"}
        if referer:
            headers["Referer"] = referer
        with self._session().open(urllib.request.Request(url, headers=headers),
                                  timeout=timeout) as r:
            data = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                data = gzip.decompress(data)
            return data.decode("utf-8", "replace")

    def _solve_challenge(self, timeout: float) -> bool:
        """按 challenge.min.js 的协议纯 HTTP 通关（verify 会给 jar 种 fct）。

        完成协议即视为通关：通关与否由下一次搜索的壳页面检测兜底验证，
        不在此处检查 jar（fct 由 verify 响应的 Set-Cookie 种下，时机由服务端定）。
        """
        try:
            self._get(self.site_url + "/", timeout)  # 领 JSESSIONID
            uid = ("".join(random.choices(string.ascii_letters + string.digits, k=10))
                   + "_" + time.strftime("%Y%m%d%H%M%S"))
            self._jar.set_cookie(http.cookiejar.Cookie(
                0, "aywcUid", uid, None, False, "heimabo.top", True, False,
                "/", True, False, None, False, None, None, {}))
            t0 = time.monotonic()
            gen_url = (f"{self.site_url}/anti/recaptcha/v4/gen"
                       f"?aywcUid={uid}&_={int(time.time() * 1000)}")
            gen = json.loads(self._get(gen_url, timeout))
            if gen.get("errno") != 0 or not gen.get("token"):
                return False
            cost = int((time.monotonic() - t0) * 1000) + 1200  # ≥2s，太快会被当机器人
            verify = (f"{self.site_url}/anti/recaptcha/v4/verify"
                      f"?token={urllib.parse.quote(gen['token'])}"
                      f"&aywcUid={uid}&costtime={cost}")
            self._get(verify, timeout, referer=f"{self.site_url}/recaptcha/v4/challenge?url={self.site_url}&s=1")
            self._solved = True
            return True
        except (ValueError, OSError, KeyError):
            return False

    # ---------- 搜索 ----------

    def _fetch_page(self, keyword: str, page: int, timeout: float) -> str:
        """抓一页结果 HTML；未通关先解一次挑战，仍是壳就返回空串。"""
        params = {"keyword": keyword, "p": page, "sos": "relevance",
                  "sofs": "all", "sot": "all", "soft": "all", "som": "auto"}
        url = f"{self.site_url}/search?" + urllib.parse.urlencode(params)
        html = self._get(url, timeout, referer=self.site_url + "/")
        if "result-resource-title" not in html:
            if not self._solve_challenge(timeout):
                return ""
            html = self._get(url, timeout, referer=self.site_url + "/")
            if "result-resource-title" not in html:
                return ""
        return html

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        with self._lock:
            try:
                html = self._fetch_page(q, 1, timeout)
            except (ValueError, OSError):
                return []
            if not html:
                return []
            rows = parse_rows(html)
            return self._fetch_details(rows, q, timeout)

    def search_more(self, query: str, page: int = 2, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q or page < 2:
            return []
        with self._lock:
            try:
                html = self._fetch_page(q, page, timeout)
            except (ValueError, OSError):
                return []
            if not html:
                return []
            rows = parse_rows(html)
            return self._fetch_details(rows, q, timeout)

    def _fetch_details(self, rows: list[dict], keyword: str, timeout: float) -> list:
        """两段式：**严格串行**抓详情页取 种子哈希。

        实测该站对同一会话的详情请求零并发容忍（3 并发就 302 弹回一半），
        顺序抓取则 10/10 全成（约 1.2s/个）。详情链接是会话级的，
        必须同会话即取即用。偶发被弹回壳页面时等 1s 重试一次，
        再失败就跳过该条继续（不能因单条失败丢掉整页）。
        """
        rows = rows[:_MAX_DETAILS]
        search_ref = f"{self.site_url}/search?keyword={urllib.parse.quote(keyword, safe='')}"
        deadline = time.monotonic() + max(timeout, 30.0)
        out: dict[str, SearchResult] = {}
        for row in rows:
            if time.monotonic() > deadline:
                break
            ih = None
            for attempt in (0, 1):
                try:
                    html = self._get(self.site_url + row["path"], timeout,
                                     referer=search_ref)
                    ih = parse_detail_hash(html)
                except (ValueError, OSError):
                    ih = None
                if ih:
                    break
                if time.monotonic() > deadline:
                    break
                time.sleep(1.0)  # 被弹回：缓一下再试
            if not ih:
                continue
            if ih in out:
                continue
            out[ih] = SearchResult(
                ih, row["title"], row["size"], None, row["added"],
                source=self.id, detail=self.site_url + row["path"])
        return list(out.values())
