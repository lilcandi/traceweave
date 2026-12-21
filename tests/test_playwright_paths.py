"""打包版 Playwright 内核路径一致性检查。

真实事故：冻结后 playwright 自己的 _transport.py 会
`env.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")`，把内核目录指向包内
`<pkg>/.local-browsers`；而 `playwright install` 写的是
`%LOCALAPPDATA%\\ms-playwright`。两者不一致 → 打包版点「登录」必报
"Executable doesn't exist at ...\\.local-browsers\\chromium-1234\\...\\chrome.exe"。

这个测试锁住"查找目录"与"安装目录"必须由同一个函数决定。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _fresh_headless(frozen: bool):
    """在干净的子进程语义里导入 headless（模拟冻结/非冻结）。"""
    code = f"""
import os, sys
sys.frozen = {frozen!r}
os.environ.pop("PLAYWRIGHT_BROWSERS_PATH", None)
from magent import headless
print(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "")
"""
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_frozen_mode_pins_browsers_to_localappdata():
    """冻结时必须把内核目录钉到 %LOCALAPPDATA%\\ms-playwright。

    少设置这个键，playwright 就会退回包内 .local-browsers → 打包版必崩。
    """
    got = _fresh_headless(frozen=True)
    assert got, "冻结模式下 PLAYWRIGHT_BROWSERS_PATH 未被设置"
    assert ".local-browsers" not in got, got
    assert got.replace("/", "\\").endswith("ms-playwright"), got
    local = os.environ.get("LOCALAPPDATA") or ""
    if local:
        assert got.lower().startswith(local.lower()), got


def test_non_frozen_mode_leaves_env_untouched():
    """源码模式不碰该变量（开发者环境已 playwright install）。"""
    assert _fresh_headless(frozen=False) == ""


def test_install_browser_flag_matches_between_caller_and_entry():
    """headless 传给自身 exe 的参数，必须与 run_ui 里判断的字符串一致。

    真实事故：headless 传 "install-browser"，run_ui 判 "--install-browser"，
    于是打包版"安装内核"按钮只是又开了一个主窗口，什么都没装。
    """
    caller = (ROOT / "magent" / "headless.py").read_text(encoding="utf-8")
    entry = (ROOT / "run_ui.py").read_text(encoding="utf-8")
    assert '"--install-browser"' in caller, "headless 未传 --install-browser"
    assert '"--install-browser"' in entry, "run_ui 未判断 --install-browser"
    assert '"install-browser"' not in caller, \
        'headless 仍在使用旧的无前导 -- 的参数（run_ui 判的是 --install-browser）'


def test_cli_spec_excludes_playwright():
    """CLI 用不到无头浏览器，spec 必须排除 playwright（否则白胖约 100MB）。

    真实事故：CLI 的 spec 里 excludes 是空的，playwright driver(约 92MB)
    被打进了 CLI 包——HANDOFF 却写着"CLI 未打包 playwright"。
    注意：用命令行参数构建会重新生成 spec 并覆盖 excludes，必须从 spec 构建。
    """
    spec = (ROOT / "MagnetSearch-cli.spec").read_text(encoding="utf-8")
    assert "excludes=['playwright']" in spec, \
        "CLI spec 未排除 playwright（会白白多出约 100MB）"
    assert "collect_all('playwright')" not in spec, \
        "CLI spec 仍在收集 playwright"


def test_ui_spec_excludes_playwright():
    """v2.0 瘦身：UI 侧也不再内置 playwright，改由可选的 headless_addon 组件包提供。

    真实变更（2026-12-21）：playwright driver（约 100MB，主要是 node.exe）曾是
    UI exe 的体积大头。JavDB 登录/无头浏览器模式本来就是可选功能，代码早就按
    "未安装也不崩"设计（见 headless.is_available() 的 ImportError 分支），只是
    spec 一直 collect_all 把它硬塞进主包。现在排除它，运行时改由
    headless._ensure_addon_on_path() 从旁边的 headless_addon 目录动态接上。
    """
    spec = (ROOT / "MagnetSearch.spec").read_text(encoding="utf-8")
    assert "excludes=['playwright']" in spec, \
        "UI spec 未排除 playwright（瘦身目标落空，仍会多出约 100MB）"
    assert "collect_all('playwright')" not in spec, \
        "UI spec 仍在收集 playwright（应改由 headless_addon 组件包提供）"


def test_addon_dir_none_when_not_frozen():
    """源码模式不需要组件包目录，直接用环境里装好的 playwright。"""
    from magent import headless
    assert headless._addon_dir() is None


def test_addon_dir_detected_when_present(tmp_path, monkeypatch):
    """冻结模式下，exe 旁边的 headless_addon 文件夹存在就应被探测到。"""
    from magent import headless

    exe_dir = tmp_path / "MagnetSearch"
    exe_dir.mkdir()
    addon = exe_dir / "headless_addon"
    addon.mkdir()
    monkeypatch.setattr(headless.sys, "frozen", True, raising=False)
    monkeypatch.setattr(headless.sys, "executable", str(exe_dir / "MagnetSearch.exe"))
    assert headless._addon_dir() == addon


def test_addon_dir_missing_returns_none(tmp_path, monkeypatch):
    """组件包目录不存在时必须如实返回 None，不能假装找到了。"""
    from magent import headless

    exe_dir = tmp_path / "MagnetSearch"
    exe_dir.mkdir()
    monkeypatch.setattr(headless.sys, "frozen", True, raising=False)
    monkeypatch.setattr(headless.sys, "executable", str(exe_dir / "MagnetSearch.exe"))
    assert headless._addon_dir() is None


def test_ensure_addon_on_path_inserts_and_is_idempotent(tmp_path, monkeypatch):
    """组件包目录要插进 sys.path 最前面，且重复调用不能重复插入。"""
    from magent import headless

    exe_dir = tmp_path / "MagnetSearch"
    exe_dir.mkdir()
    addon = exe_dir / "headless_addon"
    addon.mkdir()
    monkeypatch.setattr(headless.sys, "frozen", True, raising=False)
    monkeypatch.setattr(headless.sys, "executable", str(exe_dir / "MagnetSearch.exe"))
    original_path = list(headless.sys.path)
    try:
        headless._ensure_addon_on_path()
        assert headless.sys.path[0] == str(addon)
        headless._ensure_addon_on_path()
        assert headless.sys.path.count(str(addon)) == 1, "重复调用不应重复插入"
    finally:
        headless.sys.path[:] = original_path


def test_is_available_message_keeps_substring_for_frozen_addon_missing(monkeypatch):
    """冻结模式缺组件包时的提示，必须仍含"未安装 playwright"子串。

    真实约束：javdb_window.open_login() 用 `"未安装 playwright" in msg` 判断
    "这是不可自动修复的情况，直接报错"，而不是像"只是缺 Chromium 内核"那样
    自动触发下载。改措辞时如果把这个子串改没了，打包版用户点登录会从"清楚的
    报错"退化成误触发一次注定失败的"自动下载"转圈。
    """
    from magent import headless

    monkeypatch.setattr(headless.sys, "frozen", True, raising=False)
    monkeypatch.setattr(headless, "_ensure_addon_on_path", lambda: None)
    monkeypatch.setitem(headless.sys.modules, "playwright", None)  # 强制 import 失败
    ok, msg = headless.is_available()
    assert ok is False
    assert "未安装 playwright" in msg


# ---------- 登录流程相关的假对象 ----------

class _FakePage:
    def __init__(self, url="about:blank", closed=False):
        self.url = url
        self._closed = closed

    def is_closed(self):
        return self._closed

    def close(self):
        self._closed = True


class _FakeCtx:
    """模拟 launch_persistent_context：自带一个 about:blank 页。

    真实行为已用 Playwright 实测确认：打开后 len(pages)==2（含自带空白页），
    用户关掉登录页后 len(pages)==1 —— 所以 len(pages)>0 恒为真。
    """

    def __init__(self, pages=None, tag="ctx"):
        self.pages = pages if pages is not None else []
        self.tag = tag
        self.closed = False

    def close(self):
        self.closed = True


def test_login_loop_exits_when_user_closes_window():
    """用户关掉登录页后，等待循环必须判定为"已结束"。

    真实事故：session_login 用 `len(pctx.pages) > 0` 判"浏览器还开着"，
    而 persistent context 自带一个 about:blank 页 → 判定恒为真 →
    循环空转满 600 秒，回调永不触发。用户看到的现象是：
    登录完回到软件「没变化」，再点「登录」因为按钮仍被禁用而「无反应」。
    """
    from magent import headless

    blank = _FakePage("about:blank")
    login = _FakePage("https://javdb.com/login")

    # 用户正开着登录页 → 还在登录
    assert headless._pw_is_context_alive(_FakeCtx([blank, login]), login) is True

    # 用户关掉登录页，自带空白页仍在 → 必须判定为已结束
    login.close()
    ctx = _FakeCtx([blank, login])
    assert headless._pw_is_context_alive(ctx, login) is False, \
        "关掉登录页后仍判为 alive —— 登录回调将永不触发（旧 bug）"

    # 旧写法在这个状态下恒为真，正是卡死 600s 的原因
    assert len(ctx.pages) > 0, "前提：自带空白页使 len(pages)>0 恒成立"

    # 用户还开着别的页面（如跳转到其它链接）→ 不能提前结束
    other = _FakePage("https://javdb.com/v/abc")
    assert headless._pw_is_context_alive(_FakeCtx([blank, other]), login) is True


def test_login_detection_uses_remember_me_token_only(tmp_path, monkeypatch):
    """登录态判据只能用 remember_me_token，不能用匿名访客也有的 _jdb_session。

    真实事故：最初用 _jdb_session 判"已登录"，但实测空白 profile 匿名访问
    javdb.com 时 Chromium 也会自动写下 _jdb_session/list_mode/locale/theme，
    于是程序启动就误报「✅ 已登录」，而用户其实没登录。
    remember_me_token 只在真正登录后出现（空白 profile 对照实测确认）。

    这里直接构造两种 cookie 库，断言判定结果与实测事实一致。
    """
    import sqlite3

    from magent import headless

    def make_db(cookie_names, name):
        d = tmp_path / name / "Default" / "Network"
        d.mkdir(parents=True)
        db = d / "Cookies"
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE cookies (host_key TEXT, name TEXT)")
        for n in cookie_names:
            con.execute("INSERT INTO cookies VALUES ('javdb.com', ?)", (n,))
        con.commit()
        con.close()
        return d.parent.parent

    anon = make_db(["_jdb_session", "list_mode", "locale", "theme"], "anon")
    real = make_db(["_jdb_session", "remember_me_token", "cf_clearance"], "real")

    monkeypatch.setattr(headless, "_profile_dir", lambda: str(anon))
    assert headless.has_saved_login() is False, \
        "匿名访客（只有 _jdb_session）被误判为已登录"

    monkeypatch.setattr(headless, "_profile_dir", lambda: str(real))
    assert headless.has_saved_login() is True, \
        "真正登录（有 remember_me_token）未被识别"


def test_context_not_swapped_while_login_window_open():
    """登录窗口开着时，其它调用不得切换/关闭该上下文。

    真实事故：详情页取数会调 session_get_html → _ensure_pctx(headless=True)，
    而 _ensure_pctx 在模式不同时 close() 旧上下文 —— 会把用户正在登录的
    可见窗口当场关掉。
    """
    from magent import headless

    visible = _FakeCtx(tag="visible")
    saved = (headless._pctx, headless._pctx_headless, headless._login_active)
    try:
        headless._pctx = visible
        headless._pctx_headless = False   # 可见窗口
        headless._login_active = True     # 登录进行中
        got = headless._ensure_pctx(headless=True)
        assert got is visible, "登录中切换了上下文"
        assert not visible.closed, "登录窗口被误关（详情页取数会打断登录）"
    finally:
        headless._pctx, headless._pctx_headless, headless._login_active = saved


def test_comments_fetched_from_lazy_endpoint():
    """短评必须走懒加载端点，而不是解析详情页静态 HTML。

    真实事故：详情页只有空的 <div id="reviews" style="display:none">，
    评论永远解析出 0 条；且 UI 只在"磁力/预览也全空"时才走会话路径，
    所以有磁力的页面永远看不到评论。真实端点：/v/{code}/reviews/lastest
    """
    src = (ROOT / "magent" / "javdb.py").read_text(encoding="utf-8")
    assert "def fetch_comments" in src, "缺少 fetch_comments"
    assert "/reviews/lastest" in src, "未使用真实短评端点 /reviews/lastest"

    win = (ROOT / "magent" / "ui" / "javdb_window.py").read_text(encoding="utf-8")
    assert "fetch_comments" in win, "UI 未调用 fetch_comments，评论仍会是 0"
    # 不能只在"整页都空"时才取评论——有磁力的页面就永远取不到
    assert 'not d["magnets"] and not d["previews"] and not d["comments"]' not in win, \
        "评论仍被绑在'整页皆空才走会话'的条件上"


def test_preview_scroll_area_resizes_to_content():
    """预览图条必须 setWidgetResizable(True)。

    真实事故：为 False 时 QScrollArea 只在 setWidget 那一刻采纳 sizeHint，
    而那时 holder 还是空的 —— 实测卡在 0x4，之后 addWidget 进来的缩略图
    全被布局压成 0x0，图明明下载成功却一张都看不见。
    """
    src = (ROOT / "magent" / "ui" / "javdb_window.py").read_text(encoding="utf-8")
    assert "self.prev_scroll.setWidgetResizable(True)" in src, \
        "预览图条未开启 setWidgetResizable(True)（缩略图会被压成 0x0 不可见）"
    assert "self.prev_scroll.setWidgetResizable(False)" not in src, \
        "预览图条又改回 setWidgetResizable(False) 了"


def test_big_image_dialog_survives_gc(qapp):
    """点击大图后，窗口必须真的存在。

    真实事故：_on_evt 里 `dlg = QDialog(self); dlg.show()` 用的是局部变量，
    函数返回后对话框即被 Python 回收 —— 实测 topLevelWidgets 里一个都不剩，
    用户点击大图"没反应"。必须把对话框保存到 self 上。
    """
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QDialog

    from magent.ui.javdb_window import JavdbWindow

    w = JavdbWindow()
    before = len([d for d in qapp.topLevelWidgets() if isinstance(d, QDialog)])
    pm = QPixmap(400, 300)
    pm.fill(0x3366FF)
    w._open_big_dialog(pm, "海报")
    qapp.processEvents()
    after = len([d for d in qapp.topLevelWidgets() if isinstance(d, QDialog)])
    assert after > before, "大图窗口被 GC 回收了（点击看不到大图）"
    assert w._big_dialogs, "self._big_dialogs 未持有对话框引用"
    # 关闭后引用应释放
    for d in list(w._big_dialogs):
        d.close()
    qapp.processEvents()
    assert not w._big_dialogs, "关闭大图后引用未释放（会内存泄漏）"
    w.close()


def test_missav_button_builds_search_url(qapp, monkeypatch):
    """MissAV 按钮必须用当前搜索词拼 /search/<词>。"""
    from magent.ui import javdb_window as jw
    from magent.ui.javdb_window import JavdbWindow

    opened = []
    monkeypatch.setattr(jw.QDesktopServices, "openUrl",
                        staticmethod(lambda u: opened.append(u.toString())))
    w = JavdbWindow()
    w.qedit.setText("SONE-955")
    w.open_missav()
    assert opened and opened[-1] == "https://missav.ws/search/SONE-955", opened

    # 输入框为空时回退到选中行的番号
    w.qedit.setText("")
    w._results = [{"code": "SSIS-589", "title": "t", "v_url": "", "cover": ""}]

    class _Idx:
        def row(self):
            return 0

    w._last_row = _Idx()
    w.open_missav()
    assert opened[-1].endswith("/search/SSIS-589"), opened

    # 都没有时不能崩，给提示即可
    w.qedit.setText("")
    w._last_row = None
    w.open_missav()
    assert "请先输入" in w.status.text(), w.status.text()
    w.close()


def test_show_big_with_empty_url_warns(qapp):
    """海报还没加载好时点它，必须给出提示而不是静默无反应。"""
    from magent.ui.javdb_window import JavdbWindow

    w = JavdbWindow()
    w._show_big("", "海报")
    assert "还没加载好" in w.status.text() or "请先点选" in w.status.text(), \
        f"空 URL 时没有提示: {w.status.text()!r}"
    w.close()
    """海报解析不能假定 class 在 src 之前。

    真实事故：正则写成 <img ... class="video-cover" ... src="...">，
    而实测页面是 <img src="…" class="video-cover">（src 在前）→ cover 恒为空，
    海报永远显示不出来。
    """
    from magent.javdb import parse_detail

    html = ('<h2 class="title">T</h2>'
            '<img src="https://c0.jdbstatic.com/covers/eb/Eb4KY9.jpg" '
            'class="video-cover">')
    d = parse_detail(html, 'https://javdb.com/v/Eb4KY9')
    assert d["cover"].endswith("Eb4KY9.jpg"), \
        f"src 在前时 cover 解析失败: {d['cover']!r}"

    # 顺序反过来也要能解析
    html2 = ('<img class="video-cover" '
             'src="https://c0.jdbstatic.com/covers/ab/ABCDEF.jpg">')
    d2 = parse_detail(html2, 'https://javdb.com/v/ABCDEF')
    assert d2["cover"].endswith("ABCDEF.jpg"), \
        f"class 在前时 cover 解析失败: {d2['cover']!r}"
