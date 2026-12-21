"""PyInstaller 打包入口：MagnetSearch.exe（图形界面）。"""
import sys

# 打包版：--install-browser 用于下载无头浏览器 Chromium 内核
if "--install-browser" in sys.argv:
    # 必须与 headless._pin_browsers_path() 一致：否则内核装到包内
    # .local-browsers 而运行时找不到（或反之）。
    from magent.headless import _ensure_addon_on_path, _pin_browsers_path
    _pin_browsers_path()
    _ensure_addon_on_path()  # v2.0: playwright 可能只存在于 headless_addon 组件包里
    try:
        from playwright.__main__ import main as pw_main
    except ImportError:
        print("未检测到无头浏览器组件包（headless_addon），"
              "请下载后解压到本程序所在目录再重试。", file=sys.stderr)
        sys.exit(1)
    sys.argv = ["playwright", "install", "chromium"]
    pw_main()
    sys.exit(0)

from magent.ui.main_window import run

if __name__ == "__main__":
    sys.exit(run())
