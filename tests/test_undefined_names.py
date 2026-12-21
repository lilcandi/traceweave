"""静态检查：全包内未被定义就被读取的全局名（未导入的类/常量、拼写错误）。

这一类 bug 已经真实发生过两次（QComboBox 未导入、self._render_search 未定义），
且都只在 UI 运行到那一行时才炸——pytest 覆盖不到。故留此检查兜底。
"""
from __future__ import annotations

import ast
import builtins
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "magent"
# Qt/特性开关等由运行环境注入、或故意延迟导入的名字（保守放行）
ALLOW = {"__file__", "__name__", "__doc__", "WindowsError", "self", "cls"}


def _module_files():
    return sorted(ROOT.rglob("*.py"))


def _bound_names(tree: ast.AST) -> set:
    """模块内任意作用域绑定过的名字（保守：宁可多算，避免误报）。"""
    names: set = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                names.add((a.asname or a.name).split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                names.add(a.asname or a.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
            args = getattr(node, "args", None)
            if args:
                for a in (list(args.posonlyargs) + list(args.args)
                          + list(args.kwonlyargs)):
                    names.add(a.arg)
                if args.vararg:
                    names.add(args.vararg.arg)
                if args.kwarg:
                    names.add(args.kwarg.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, (ast.alias,)):
            names.add((node.asname or node.name).split(".")[0])
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            names.update(node.names)
    return names


def test_no_undefined_global_reads():
    ok = set(dir(builtins)) | ALLOW
    problems = []
    for path in _module_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        defined = _bound_names(tree) | ok
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                if node.id not in defined:
                    rel = path.relative_to(ROOT.parent)
                    problems.append(f"{rel}:{node.lineno}: 读取了未定义的名字 {node.id!r}")
    assert not problems, "发现未定义的名字:\n" + "\n".join(problems)


# Qt 基类/信号与内部约定注入的属性，不参与"赋值检查"
_QT_BASE = {
    "setWindowTitle", "resize", "setCentralWidget", "statusBar", "accept",
    "saveGeometry", "restoreGeometry",
    "reject", "beginResetModel", "endResetModel", "setEnabled", "setToolTip",
    "setChecked", "setText", "show", "close", "setStyleSheet", "setLayout",
    # QGraphicsView 常用方法（graph_dialog）
    "setRenderHint", "setDragMode", "setBackgroundBrush", "scale",
}


def _known_attribute_names() -> set:
    """全仓"合法的 self.X"名字集合：任何函数名、类属性、模块级赋值。

    覆盖方法引用（self._send）、Signal（self.crawler_stopped）、
    跨方法共享的实例属性（self._token）等所有正当用法。
    """
    names: set = set()
    for path in _module_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(node.name)
            elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
                names.add(node.attr)          # self.x = ... / 类属性
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                names.add(node.id)            # 模块级赋值 / Signal
    return names


def test_self_attributes_exist_somewhere():
    """self.X 读取：X 必须在全仓某处被定义过。

    真实事故：javdb_window 把登录按钮存成局部变量 login_btn，却写
    self.login_btn.setEnabled(False) —— 点「登录」立刻 AttributeError。
    被引用的方法名/Signal 都在全仓有定义，只有这种笔误不会。
    """
    known = _known_attribute_names() | _QT_BASE
    problems = []
    for path in _module_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load)
                    and isinstance(node.value, ast.Name) and node.value.id == "self"
                    and node.attr not in known):
                rel = path.relative_to(ROOT.parent)
                problems.append(f"{rel}:{node.lineno}: self.{node.attr} 全仓未定义")
    assert not problems, "self 属性全仓未定义:\n" + "\n".join(problems)


def test_ui_windows_construct_and_slots_run(qapp):
    """运行时冒烟：真造窗口 + 真调槽函数。

    静态分析分不清「_build_ui 里赋值的控件」和「真忘了赋值」，所以顺序类
    初始化 bug（self._last_row 只在点击后赋值、登录回调先读它）只有跑一遍
    才抓得到。网络与浏览器全部 mock，保持离线。
    """
    from unittest.mock import patch

    from magent.ui.javdb_window import JavdbWindow
    from magent.ui.subs_dialog import SubsDialog

    with patch("magent.ui.javdb_window.headless_mod.is_available",
               return_value=(True, "ok")), \
         patch("magent.ui.javdb_window.headless_mod.session_login"), \
         patch("magent.ui.javdb_window.javdb.search", return_value=[]), \
         patch("magent.ui.javdb_window.javdb.ranking", return_value=[]), \
         patch("magent.ui.javdb_window.javdb.new_releases", return_value=[]):
        w = JavdbWindow()
        w.open_login()
        w._on_login_done((True, ""))     # 未点过表格 → 旧代码在此 AttributeError
        w._switch_list("daily")
        w._switch_list("new")
        w.kind_box.setCurrentIndex(1)
        SubsDialog().do_search()


def test_login_auto_installs_missing_chromium(qapp):
    """内核缺失（便携版首次使用）时点「登录」应自动下载，而不是只报错。

    打包版用户没有 python/pip，跑不了 `playwright install` —— 旧提示等于死路。
    """
    from unittest.mock import patch

    from magent.ui.javdb_window import JavdbWindow

    missing = (False, "缺少 Chromium 内核（点「🔑 登录」会自动下载）")
    installed: list = []
    logged_in: list = []

    def fake_install(on_done):
        installed.append(True)
        on_done(True, "就绪")

    with patch("magent.ui.javdb_window.headless_mod.is_available",
               return_value=missing), \
         patch("magent.ui.javdb_window.headless_mod.ensure_browser_async",
               side_effect=fake_install), \
         patch("magent.ui.javdb_window.headless_mod.session_login",
               side_effect=lambda url, on_done=None: logged_in.append(url)):
        w = JavdbWindow()
        w.open_login()
        qapp.processEvents()
    assert installed, "内核缺失却没有触发下载"
    assert logged_in, "下载成功后没有继续登录"

    # 下载失败必须如实报错，且不误报成功
    failed: list = []
    with patch("magent.ui.javdb_window.headless_mod.is_available",
               return_value=missing), \
         patch("magent.ui.javdb_window.headless_mod.ensure_browser_async",
               side_effect=lambda cb: cb(False, "网络不通")), \
         patch("magent.ui.javdb_window.headless_mod.session_login",
               side_effect=lambda url, on_done=None: failed.append(url)):
        w = JavdbWindow()
        w.open_login()
        qapp.processEvents()
    assert not failed, "下载失败却仍然打开登录窗口"
    assert "网络不通" in w.status.text()

    # playwright 本身未装时不该去下载内核（那是 python 依赖问题）
    with patch("magent.ui.javdb_window.headless_mod.is_available",
               return_value=(False, "未安装 playwright（pip install playwright）")), \
         patch("magent.ui.javdb_window.headless_mod.ensure_browser_async") as eb:
        w = JavdbWindow()
        w.open_login()
        qapp.processEvents()
    assert not eb.called, "playwright 缺失时不应尝试下载内核"
