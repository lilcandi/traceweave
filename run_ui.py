"""PyInstaller 打包入口：MagnetSearch.exe（图形界面）。"""
import sys

# 打包版：--install-browser 用于下载无头浏览器 Chromium 内核
if "--install-browser" in sys.argv:
    # 必须与 headless._pin_browsers_path() 一致：否则内核装到包内
    # .local-browsers 而运行时找不到（或反之）。
    from magent.headless import _pin_browsers_path
    _pin_browsers_path()
    from playwright.__main__ import main as pw_main
    sys.argv = ["playwright", "install", "chromium"]
    pw_main()
    sys.exit(0)

from magent.ui.main_window import run

if __name__ == "__main__":
    sys.exit(run())
