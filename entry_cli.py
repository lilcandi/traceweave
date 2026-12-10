"""PyInstaller 打包入口：MagnetSearch-cli.exe（命令行工具）。"""
import sys

from magent.cli import main

if __name__ == "__main__":
    sys.exit(main())
