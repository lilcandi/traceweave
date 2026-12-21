"""搜索源插件基类与公共工具（纯标准库，零第三方依赖）。"""
from __future__ import annotations

import gzip
import http.client
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE  # 部分站点证书链不全，只做展示用途的检索可放宽

_PROXY: dict | None = None
_opener_cache: dict = {}
# 代理 TCP 连通性缓存：proxy串 → (是否存活, 复查截止时间)。
# 配置了代理但代理软件没开（如 Clash 已退出）时，所有源都会在死代理上
# 连接失败 → "不连代理就搜不出任何结果"。此处判死后自动降级直连。
_proxy_alive_cache: dict = {}
_ALIVE_TTL_OK = 60.0     # 存活结果缓存 60s（存活时 TCP 探测 <1ms，缓存只为省去重复探测）
_ALIVE_TTL_DEAD = 10.0   # 判死只缓存 10s，代理软件随后启动能快速自动恢复
# 最近一次"代理不可用已降级直连"的代理串（供状态展示/诊断读取）
proxy_fallback_active: str | None = None


RUNTIME = {"headless": False, "auto_proxy": ""}


def set_proxy(proxy: str) -> None:
    """设置全局网络代理（http://127.0.0.1:7890 等）；空串=直连。"""
    global _PROXY, proxy_fallback_active
    p = (proxy or "").strip()
    _PROXY = {"http": p, "https": p} if p else None
    proxy_fallback_active = None


def _proxy_ok(proxy_url: str) -> bool:
    """TCP 连通性探测（带 TTL 缓存）。连接被拒是本机立刻返回的，探测开销可忽略。"""
    import socket
    from urllib.parse import urlparse
    now = time.monotonic()
    hit = _proxy_alive_cache.get(proxy_url)
    if hit and hit[1] > now:
        return hit[0]
    ok = False
    try:
        u = urlparse(proxy_url if "://" in proxy_url else "http://" + proxy_url)
        host = u.hostname or "127.0.0.1"
        port = u.port or 7890
        with socket.create_connection((host, port), timeout=2.0):
            ok = True
    except (OSError, ValueError):
        ok = False
    _proxy_alive_cache[proxy_url] = (ok, now + (_ALIVE_TTL_OK if ok else _ALIVE_TTL_DEAD))
    return ok


def _opener_for(proxy: str):
    """按代理串取 opener（带缓存，键即代理串，改代理自然生效无需失效）。

    "" 表示强制直连：ProxyHandler({}) 屏蔽系统/环境变量代理——
    裸 urlopen 会读 getproxies()，导致"健康检查说直连可用、
    实际搜索却走了失效的系统代理"的语义分裂。
    所有 opener 统一挂宽松 SSL 上下文，避免直连关校验、走代理却开校验。
    """
    if proxy not in _opener_cache:
        _opener_cache[proxy] = urllib.request.build_opener(
            urllib.request.ProxyHandler(
                {"http": proxy, "https": proxy} if proxy else {}),
            urllib.request.HTTPSHandler(context=_CTX),
        )
    return _opener_cache[proxy]


def _is_timeout(e: Exception) -> bool:
    """超时类错误（站点不响应/丢包）。重试只会把等待时间翻倍，
    死站多域名轮换时最坏等待被放大到分钟级，故直接失败降级。"""
    if isinstance(e, TimeoutError):  # socket.timeout 在 3.10+ 是它的别名
        return True
    reason = getattr(e, "reason", None)  # urllib 把超时包在 URLError.reason 里
    return isinstance(reason, TimeoutError) or "timed out" in str(reason).lower()


# S-1：区分“真实 0 结果”与“网络不可达”。源适配器大多自己 try/except
# 把连接失败/超时吞成 []，调用方（_web_search）看不到异常；这里用线程
# 本地变量在 http_get_bytes 真正命中网络层异常时记一笔，调用方在“同一
# 线程”里读取（见 main_window._call_bounded 的注释）。
_net_err_local = threading.local()

# 自动代理（need_proxy 源专用，避免污染全局代理配置）：
# _web_search 在调用 need_proxy 源前，把 auto_proxy 写进线程本地变量；
# _open() 在该线程内读取它作为默认代理。因为每个源调用都跑在 _call_bounded
# 新建的独立线程里，线程本地变量天然隔离，不会串到直连源。
_auto_proxy_local = threading.local()


def _set_thread_auto_proxy(proxy: str) -> None:
    _auto_proxy_local.proxy = proxy or ""


def _get_thread_auto_proxy() -> str:
    return getattr(_auto_proxy_local, "proxy", "")


def reset_network_error_flag() -> None:
    """清空当前线程的“命中过网络层异常”标志位（调用方在发起单源请求前复位）。"""
    _net_err_local.hit = False


def mark_network_error() -> None:
    """标记当前线程本轮请求命中过网络层异常（连接被拒/DNS失败/超时/协议错误等）。"""
    _net_err_local.hit = True


def pop_network_error_flag() -> bool:
    """读取并清空当前线程的标志位。"""
    hit = getattr(_net_err_local, "hit", False)
    _net_err_local.hit = False
    return hit


def _open(req: urllib.request.Request, timeout: float, proxy: str | None = None):
    """发起请求。proxy=None 用全局配置；"" 强制直连；其他值走该代理。

    健康检查需要"同一个源分别测直连与代理"，靠显式 proxy 参数实现，
    不去改全局状态（否则会干扰正在进行的搜索）；显式指定的代理如实探测，
    绝不降级——否则健康检查会谎报代理可用。
    全局路径（proxy=None）在代理端口没监听时自动降级直连：
    用户配置了代理但代理软件没开时，直连可达的源（apibay/0cili/bitsearch
    等）仍然出结果，而不是所有源全军覆没。
    """
    global proxy_fallback_active
    if proxy is not None:
        return _opener_for(proxy).open(req, timeout=timeout)
    if _PROXY:
        p = next(iter(_PROXY.values()))
        if _proxy_ok(p):
            proxy_fallback_active = None
            return _opener_for(p).open(req, timeout=timeout)
        proxy_fallback_active = p
        return _opener_for("").open(req, timeout=timeout)
    # 全局未配置代理时，检查当前线程是否被标记为 need_proxy 源（自动探测到的代理）
    auto = _get_thread_auto_proxy()
    if auto and _proxy_ok(auto):
        proxy_fallback_active = None
        return _opener_for(auto).open(req, timeout=timeout)
    return _opener_for("").open(req, timeout=timeout)


_HEX40 = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{40}(?![0-9a-fA-F])")
_SIZE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*([KMGT]i?B)", re.I)
_UNITS = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3, "TB": 1024**4,
          "KIB": 1024, "MIB": 1024**2, "GIB": 1024**3, "TIB": 1024**4}


def parse_size(text: str) -> int:
    """"3.3GB" / "720 MiB" → 字节数；无法解析返回 0。"""
    m = _SIZE.search(text or "")
    if not m:
        return 0
    try:
        return int(float(m.group(1)) * _UNITS[m.group(2).upper()])
    except (ValueError, KeyError):
        return 0


def extract_infohash(text: str) -> str | None:
    m = _HEX40.search(text or "")
    return m.group(0).lower() if m else None


def parse_rfc822(text: str) -> int | None:
    """RSS pubDate（RFC822）→ Unix 时间戳；解析失败返回 None。"""
    try:
        from email.utils import parsedate_to_datetime
        return int(parsedate_to_datetime((text or "").strip()).timestamp())
    except Exception:
        return None


def to_int(text: str, default: int = 0) -> int:
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return default


class SearchResult(dict):
    """统一结果字段：infohash/name/total_size/seeders/added/source。"""

    def __init__(self, infohash: str, name: str = "", total_size: int = 0,
                 seeders: int | None = None, added: int | None = None,
                 source: str = "", **extra):
        super().__init__(
            infohash=(infohash or "").lower(),
            name=name or "",
            total_size=int(total_size or 0),
            seeders=seeders,
            added=added,
            source=source,
            **extra,
        )


class SearchSource:
    """站点适配器基类：子类实现 search()，返回 SearchResult 列表。

    所有网络异常都应转化为返回 []（由调用方统计失败源数量），
    单个源的不可用绝不能影响其它源与 UI。
    """

    id: str = ""
    name: str = ""
    enabled_by_default: bool = True
    need_proxy: bool = False   # S-6：该源在当前网络环境下是否需要代理才能连通
    site_url: str = ""         # 站点首页（健康检查/浏览器打开用）
    probe_url: str = ""        # 健康检查探测地址
    probe_marker: str = ""     # 探测页应包含的标记（空=只看 HTTP 200）
    supports_more: bool = False  # 是否支持"继续搜索"翻页
    initial_pages: int = 1       # 常规搜索已消耗的页数
    more_rounds: int = 0         # "继续搜索"还能点几次
    search_budget: float = 0.0   # 单源硬超时（秒）；0=用 web_timeout+10 的默认值。
    # 两段式抓详情/需解 JS 挑战的源应显式设大（如 heimabo），否则并发搜索时
    # 会被 UI 的硬超时提前放弃——结果直接丢失，而它又是中文命中主力。

    def search(self, query: str, timeout: float = 12.0) -> list:
        raise NotImplementedError

    def search_more(self, query: str, page: int = 1, timeout: float = 12.0) -> list:
        """继续搜索：返回指定页码的增量结果；不支持翻页的源返回 []。"""
        return []

    def probe(self, timeout: float = 10.0, proxy: str | None = None) -> tuple[bool, str, str]:
        """健康检查：返回 (可达, 状态标签, 详情)。

        proxy=None 用全局配置；"" 强制直连；其他值走该代理（供"直连/代理"分别探测）。
        """
        import time as _t
        if not self.probe_url:
            return False, "❌ 未配置", ""
        t0 = _t.monotonic()
        try:
            html = self._http_get(self.probe_url, timeout, proxy=proxy)
        except Exception as e:
            return False, "❌ 不可达", f"{type(e).__name__}"
        ms = int((_t.monotonic() - t0) * 1000)
        if "Just a moment" in html:
            return True, "⚠ CF盾", f"{ms}ms（需浏览器验证）"
        if 'name="rdata"' in html or "网址安全中心" in html:
            return True, "⚠ JS挑战", f"{ms}ms（需无头浏览器）"
        marker = self.probe_marker
        if marker and marker not in html:
            return True, "⚠ 结构变更", f"{ms}ms（页面缺预期标记）"
        return True, "✅ 可用", f"{ms}ms"

    @staticmethod
    def _http_get(url: str, timeout: float = 12.0, headers: dict | None = None,
                  proxy: str | None = None) -> str:
        data = SearchSource.http_get_bytes(url, timeout, headers, proxy)
        # 编码嗅探：HTTP 头之外的页面 meta charset / XML 声明（RSS 常见），
        # 站点用 GBK 等非 UTF-8 编码时避免中文静默乱码
        m = re.search(rb'charset=["\']?([A-Za-z0-9_\-]+)', data[:2048])
        if m:
            enc = m.group(1).decode("ascii", "replace")
            if enc.lower() not in ("utf-8", "utf8"):
                try:
                    return data.decode(enc)
                except (LookupError, UnicodeDecodeError):
                    pass
        return data.decode("utf-8", "replace")

    @staticmethod
    def http_get_bytes(url: str, timeout: float = 12.0, headers: dict | None = None,
                       proxy: str | None = None, data: bytes | None = None) -> bytes:
        """发起 HTTP 请求并返回响应体；data 非 None 时为 POST（JSON API 用）。"""
        h = {"User-Agent": UA, "Accept-Encoding": "gzip",
             "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6"}
        if headers:
            h.update(headers)
        last_err: Exception | None = None
        for attempt in (0, 1):  # 瞬态网络错误自动重试一次（超时不重试）
            if attempt:
                time.sleep(0.8)
            try:
                req = urllib.request.Request(url, data=data, headers=h)
                with _open(req, timeout, proxy) as r:
                    data = r.read()
                    if r.headers.get("Content-Encoding") == "gzip":
                        data = gzip.decompress(data)
                    return data
            except (urllib.error.URLError, OSError, TimeoutError) as e:
                last_err = e
                if _is_timeout(e):
                    break
            except http.client.HTTPException as e:
                # IncompleteRead/BadStatusLine 等协议层异常归一化为 OSError，
                # 调用方只需捕 (ValueError, OSError)
                last_err = OSError(f"HTTP protocol error: {e}")
        mark_network_error()   # S-1：本次请求确认命中网络层异常，再抛给调用方
        raise last_err  # type: ignore[misc]


def race_mirrors(mirrors, fetch, timeout: float):
    """并发请求全部镜像，返回最先拿到的非空结果；全部失败/为空返回 []。

    串行轮换时第一个镜像被墙就要白等一个完整 timeout（yts 3 镜像最坏 36s）。
    fetch(mirror) -> list，抛异常视为该镜像失败。慢镜像线程不等待，自然结束。
    """
    import concurrent.futures as _cf
    mirrors = list(mirrors)
    if not mirrors:
        return []
    if len(mirrors) == 1:
        try:
            return fetch(mirrors[0]) or []
        except Exception:
            return []
    ex = _cf.ThreadPoolExecutor(max_workers=len(mirrors), thread_name_prefix="mirror")
    try:
        futs = [ex.submit(fetch, m) for m in mirrors]
        try:
            for f in _cf.as_completed(futs, timeout=timeout + 2):
                try:
                    rows = f.result()
                except Exception:
                    continue
                if rows:
                    return rows
        except _cf.TimeoutError:
            pass
        return []
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
