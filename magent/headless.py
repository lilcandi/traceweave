"""无头浏览器取页（Playwright/Chromium）：绕过 JS 挑战门。

设计约束：
- 懒加载——未开启开关时零开销，exe 也不强依赖 playwright；
- 同步 API 必须固定线程使用，所有取页任务串行通过单线程执行器；
- 浏览器实例进程内复用，关闭时统一释放。
"""
from __future__ import annotations

import glob
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_lock = threading.Lock()
_exec: ThreadPoolExecutor | None = None
_pw = None        # playwright 同步 API
_browser = None
_browser_proxy = ""   # 浏览器实例创建时的代理（运行中改配置可感知重建）
_pctx = None          # 持久化会话上下文（JavDB 登录态等）
_pctx_headless = True
_pctx_proxy = ""      # 会话上下文创建时的代理
_login_active = False  # 可见登录窗开着时为 True（禁止其它调用切换上下文）
_failed = False   # 初始化失败后不再反复尝试


def _pin_browsers_path() -> None:
    """冻结环境下锁定浏览器目录，必须在导入 playwright 前执行。

    playwright 自己的 _transport.py 在 frozen 时会
    `env.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")`，即把内核目录指向
    包内 `<pkg>/.local-browsers`；而 `playwright install` 写的是
    `%LOCALAPPDATA%\\ms-playwright` —— 两者不一致，于是打包版必然报
    "Executable doesn't exist at ...\\.local-browsers\\chromium-1234\\..."。
    因为是 setdefault，先设好环境变量即可让"查找"和"安装"指向同一个目录。
    """
    if not getattr(sys, "frozen", False):
        return
    if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = os.path.join(local, "ms-playwright")


def _addon_dir() -> Path | None:
    """打包版「无头浏览器组件包」目录（主 exe 旁边的 headless_addon 文件夹）。

    v2.0 瘦身：主 UI exe 不再内置 playwright（约省 100MB）。需要 JavDB 登录/
    无头浏览器模式的用户，另外下载 headless_addon 组件包解压到这里即可；
    源码模式不需要这一步（系统环境里 `pip install playwright` 即可）。
    """
    if not getattr(sys, "frozen", False):
        return None
    d = Path(sys.executable).resolve().parent / "headless_addon"
    return d if d.is_dir() else None


def _ensure_addon_on_path() -> None:
    """若组件包目录存在且尚未加入 sys.path，插到最前面，使里面的 playwright 可被 import。

    必须在每个 `import playwright` / `from playwright...` 之前调用——懒加载意味着
    这些 import 散落在各函数里，不能只在模块加载时调一次就当作一劳永逸。
    """
    d = _addon_dir()
    if d is not None:
        p = str(d)
        if p not in sys.path:
            sys.path.insert(0, p)


_pin_browsers_path()
_ensure_addon_on_path()


def _profile_dir() -> str:
    from . import config
    d = config.DATA_DIR / "browser_profile"
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


def session_available() -> bool:
    return _pctx is not None


def is_available() -> tuple[bool, str]:
    """返回 (是否可用, 原因说明)。"""
    _ensure_addon_on_path()
    try:
        import playwright  # noqa: F401
    except ImportError:
        if getattr(sys, "frozen", False):
            # 保留「未安装 playwright」前缀：javdb_window.open_login() 靠这个
            # 子串判断「不可自动修复，直接报错」，改措辞时别把子串改没了。
            return False, ("未安装 playwright（缺少无头浏览器组件包，请下载 "
                           "MagnetSearch-headless-addon 解压到程序目录的 "
                           "headless_addon 文件夹）")
        return False, "未安装 playwright（pip install playwright）"
    if _chromium_paths():
        return True, "就绪"
    if getattr(sys, "frozen", False):
        # 打包版用户没有 python/pip，跑不了 playwright install
        return False, "缺少 Chromium 内核（点「🔑 登录」会自动下载）"
    return False, "缺少 Chromium 内核（playwright install chromium）"


def _chromium_paths() -> list[str]:
    root = os.environ.get("PLAYWRIGHT_BROWSERS_PATH",
                          str(Path.home() / "AppData" / "Local" / "ms-playwright"))
    return glob.glob(os.path.join(root, "chromium-*", "chrome-win*", "chrome.exe"))


def ensure_browser_async(on_done) -> threading.Thread:
    """后台安装 Chromium 内核；on_done(ok: bool, msg: str) 在子线程回调。"""

    def _run():
        _ensure_addon_on_path()
        try:
            import playwright  # noqa: F401
        except ImportError:
            if getattr(sys, "frozen", False):
                on_done(False, "未检测到无头浏览器组件包，请下载 headless_addon 解压到程序目录")
            else:
                on_done(False, "未安装 playwright，请先: pip install playwright")
            return
        if _chromium_paths():
            on_done(True, "Chromium 内核已就绪")
            return
        exe = sys.executable
        cmd = [exe, "-m", "playwright", "install", "chromium"]
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--install-browser"]  # 打包版内嵌安装入口
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
            ok = _chromium_paths() and r.returncode == 0
            on_done(bool(ok), "Chromium 内核就绪" if ok else f"安装失败: {r.stderr[-120:]}")
        except Exception as e:
            on_done(False, f"安装异常: {e}")

    t = threading.Thread(target=_run, daemon=True, name="pw-install")
    t.start()
    return t


def get_html(url: str, timeout: float = 30.0, wait_selector: str | None = None) -> str:
    """渲染目标页面并返回最终 HTML（含 JS 执行后的 DOM）。

    playwright 同步 API 有线程亲和性：初始化与所有页面操作
    必须发生在同一线程，故全部任务串行提交给专用执行器。
    """
    global _failed
    if _failed:
        raise RuntimeError("无头浏览器初始化失败（本次会话内不再尝试）")
    global _exec
    if _exec is None:
        with _lock:
            if _exec is None:
                _exec = ThreadPoolExecutor(max_workers=1, thread_name_prefix="headless")
    try:
        fut = _exec.submit(_task, url, timeout, wait_selector)
        return fut.result(timeout=timeout + 20)
    except Exception as e:
        if "Executable" in str(e) or "install" in str(e).lower():
            _failed = True
        raise


def _task(url: str, timeout: float, wait_selector: str | None) -> str:
    """执行器线程内：懒初始化浏览器并渲染页面。"""
    global _pw, _browser, _browser_proxy
    from . import config
    proxy = (config.load().get("proxy") or "").strip()
    if _browser is not None and proxy != _browser_proxy:
        try:  # 代理配置已变更：关闭旧浏览器，下方按新代理重建
            _browser.close()
        except Exception:
            pass
        _browser = None
    if _browser is None:
        _ensure_addon_on_path()
        from playwright.sync_api import sync_playwright
        _pw = _pw or sync_playwright().start()
        _browser = _pw.chromium.launch(
            headless=True,
            proxy={"server": proxy} if proxy else None)
        _browser_proxy = proxy
    page = _browser.new_page(user_agent=(
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"))
    try:
        page.goto(url, timeout=int(timeout * 1000), wait_until="domcontentloaded")
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass  # 部分站点有长轮询，networkidle 等不满属正常
        if wait_selector:
            try:
                page.wait_for_selector(wait_selector, timeout=8000)
            except Exception:
                pass
        return page.content()
    finally:
        page.close()


def shutdown() -> None:
    ex = _exec
    if ex is None:
        return
    ex.submit(_shutdown_impl).result(timeout=10)


def _shutdown_impl() -> None:
    global _browser, _pw, _pctx
    try:
        if _pctx:
            _pctx.close()
        if _browser:
            _browser.close()
        if _pw:
            _pw.stop()
    except Exception:
        pass
    _browser = _pw = _pctx = None


# ---------- 持久化会话（登录态浏览器） ----------

def _ensure_pctx(headless: bool = True):
    """在 _exec 线程内调用；可见登录窗与无头会话互斥（同一 profile）。

    例外：登录进行中（_login_active）绝不切换/关闭上下文——否则详情页取数
    会调 session_get_html → _ensure_pctx(headless=True)，把用户正在用的
    可见登录窗口当场关掉。此时直接复用现有上下文（可见的也能抓 HTML）。
    """
    global _pctx, _pw, _pctx_headless, _pctx_proxy
    from . import config
    proxy = (config.load().get("proxy") or "").strip()
    if _pctx is not None and _login_active:
        return _pctx  # 登录窗开着：即便代理配置变了也不切换/关闭上下文
    if _pctx is not None and _pctx_headless == headless and proxy == _pctx_proxy:
        return _pctx
    if _pctx is not None:
        try:
            _pctx.close()
        except Exception:
            pass
        _pctx = None
    _ensure_addon_on_path()
    from playwright.sync_api import sync_playwright
    if _pw is None:
        _pw = sync_playwright().start()
    _pctx = _pw.chromium.launch_persistent_context(
        _profile_dir(), headless=headless,
        proxy={"server": proxy} if proxy else None,
        viewport={"width": 1280, "height": 850} if not headless else None)
    _pctx_headless = headless
    _pctx_proxy = proxy
    return _pctx


def session_get_html(url: str, timeout: float = 30.0,
                     wait_selector: str | None = None) -> str:
    """经持久化会话（含登录 cookie）渲染页面并返回 HTML。"""
    _ensure_executor()
    fut = _exec.submit(_session_html_task, url, timeout, wait_selector)
    return fut.result(timeout=timeout + 25)


def _session_html_task(url: str, timeout: float, wait_selector: str | None) -> str:
    pctx = _ensure_pctx(headless=True)
    page = pctx.new_page()
    try:
        page.goto(url, timeout=int(timeout * 1000), wait_until="domcontentloaded")
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        if wait_selector:
            try:
                page.wait_for_selector(wait_selector, timeout=8000)
            except Exception:
                pass
        return page.content()
    finally:
        page.close()


def session_get_bytes(url: str, timeout: float = 25.0) -> bytes:
    """经持久化会话的 request 上下文抓取二进制（共享登录 cookie 与浏览器 TLS）。"""
    _ensure_executor()
    fut = _exec.submit(_session_bytes_task, url, timeout)
    return fut.result(timeout=timeout + 25)


def _session_bytes_task(url: str, timeout: float) -> bytes:
    pctx = _ensure_pctx(headless=True)
    resp = pctx.request.get(url, timeout=int(timeout * 1000))
    if resp.status != 200:
        raise RuntimeError(f"HTTP {resp.status}")
    return resp.body()


def session_login(login_url: str, on_done=None) -> None:
    """打开可见浏览器供用户登录；**登录成功即自动关窗并回调**。

    用户不该被要求"记得关掉浏览器窗口"——所以这里主动轮询登录态：
    一旦 cookie 出现 remember_me_token 就立即收尾；用户提前手动关窗也算完成。
    都没等到则 600 秒超时。
    """

    def _task():
        global _pctx, _login_active
        ok, err = True, ""
        try:
            _ensure_executor()
            _login_active = True
            pctx = _ensure_pctx(headless=False)
            page = pctx.new_page()
            page.goto(login_url, timeout=45000, wait_until="domcontentloaded")
            deadline = time.time() + 600
            while time.time() < deadline:
                # 登录成功 → 立刻收尾（不必等用户关窗）
                if _logged_in_live(pctx):
                    break
                # 用户主动关掉窗口 → 也算结束
                if not _pw_is_context_alive(pctx, page):
                    break
                time.sleep(1.0)
            try:
                pctx.close()
            except Exception:
                pass
            _pctx = None
            # 如实回报，不谎报成功
            if not _cookies_saved():
                err = "未检测到登录态（可能未登录或登录未完成）"
        except Exception as e:
            ok, err = False, f"{type(e).__name__}: {e}"
        finally:
            _login_active = False
        if on_done:
            on_done(ok, err)

    _ensure_executor()
    _exec.submit(_task)


def _cookies_saved() -> bool:
    """profile 里是否已有 JavDB 登录态。

    判据只用 remember_me_token：实测匿名访客访问 javdb.com 时，Chromium
    也会自动写下 _jdb_session / list_mode / locale / theme，所以"有 _jdb_session"
    不等于"已登录"——这曾导致启动就误报「✅ 已登录」。
    remember_me_token 只在真正登录后才出现（已用空白 profile 对照验证）。
    """
    import sqlite3
    from pathlib import Path
    db = Path(_profile_dir()) / "Default" / "Network" / "Cookies"
    if not db.exists():
        return False
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = con.execute(
                "SELECT name FROM cookies WHERE host_key LIKE '%javdb%'"
            ).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return False
    return "remember_me_token" in {r[0] for r in rows}


def _logged_in_live(pctx) -> bool:
    """从浏览器内存实时读 cookie 判登录态（不依赖落盘，无需等窗口关闭）。"""
    try:
        return any(c.get("name") == "remember_me_token" for c in pctx.cookies())
    except Exception:
        return False


def has_saved_login() -> bool:
    """UI 用：本地是否已有 JavDB 登录态（不联网）。"""
    return _cookies_saved()


def _pw_is_context_alive(pctx, login_page=None) -> bool:
    """用户是否还开着浏览器窗口。

    persistent context 会自带一个 about:blank 页，所以不能只看 len(pages)>0
    （那恒为真，登录回调永远不触发）。判定规则：
    - 登录页还开着 → 还在登录；
    - 除空白页外还有别的页面 → 还在用；
    - 只剩空白页 → 视为已关闭。
    """
    try:
        pages = pctx.pages
    except Exception:
        return False
    if login_page is not None:
        try:
            if not login_page.is_closed():
                return True
        except Exception:
            return False
    for p in pages:
        try:
            if p.is_closed():
                continue
            if p is login_page:
                return True
            if (p.url or "") not in ("", "about:blank"):
                return True
        except Exception:
            continue
    return False


def _ensure_executor():
    global _exec
    if _exec is None:
        with _lock:
            if _exec is None:
                _exec = ThreadPoolExecutor(max_workers=1, thread_name_prefix="headless")
