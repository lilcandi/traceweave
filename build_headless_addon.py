r"""构建可选的「无头浏览器组件包」(headless_addon)。

v2.0 瘦身背景：MagnetSearch.spec 不再内置 playwright（主 UI exe 省约 100MB）。
JavDB 登录 / 无头浏览器模式（绕过 BTSOW 等 JS 挑战站）需要 playwright 时，
用户另外下载本脚本生成的组件包，解压出的 headless_addon 文件夹放到
MagnetSearch.exe 同级目录即可——magent.headless._ensure_addon_on_path()
运行时会自动把它插进 sys.path。

用法（Windows，Python 不在 PATH，用完整路径）：
    C:\Users\candi\AppData\Local\Programs\Python\Python312\python.exe build_headless_addon.py

产物：
    dist/headless_addon/                   —— 解压目标文件夹本体（调试用）
    dist/MagnetSearch-headless-addon.zip   —— 实际分发的压缩包

注意：
- 这里用 `pip install --target` 而不是再开一个 PyInstaller spec，因为我们只是要
  把 playwright 这个纯 Python 包（+ 它的 greenlet/pyee 等依赖）原样放进一个能被
  sys.path.insert 的文件夹，不需要再生成一个可执行文件。
- Chromium 浏览器内核本身不在这个包里（它一直就是运行时按需下载到
  %LOCALAPPDATA%\\ms-playwright，体积与打包方式无关，见 headless.py）。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
ADDON_DIR = DIST / "headless_addon"
ZIP_PATH = DIST / "MagnetSearch-headless-addon.zip"


def main() -> int:
    DIST.mkdir(parents=True, exist_ok=True)
    if ADDON_DIR.exists():
        shutil.rmtree(ADDON_DIR)
    ADDON_DIR.mkdir(parents=True)

    print(f"pip install --target {ADDON_DIR} playwright ...")
    r = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--target", str(ADDON_DIR),
         "--no-compile", "playwright>=1.40"],
        check=False,
    )
    if r.returncode != 0:
        print("pip install 失败，组件包未生成", file=sys.stderr)
        return 1

    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    archive_base = str(ZIP_PATH.with_suffix(""))
    shutil.make_archive(archive_base, "zip", root_dir=str(DIST), base_dir="headless_addon")

    size_mb = ZIP_PATH.stat().st_size / (1024 * 1024)
    print(f"组件包已生成: {ZIP_PATH} ({size_mb:.1f} MB)")
    print("使用方法：解压出的 headless_addon 文件夹放到 MagnetSearch.exe 同级目录即可。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
