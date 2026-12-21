# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = [('magent/assets/icon.ico', 'magent/assets'),
         ('magent/assets/icon.png', 'magent/assets')]
binaries = []
hiddenimports = []
tmp_ret = collect_all('libtorrent')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
# v2.0 瘦身：playwright 不再内置（约省 100MB）。JavDB 登录/无头浏览器模式改由
# 可选的 headless_addon 组件包提供（见 build_headless_addon.py），运行时
# headless._ensure_addon_on_path() 会把它插进 sys.path。


a = Analysis(
    ['run_ui.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['playwright'],  # 不再内置，见上方注释；由 headless_addon 组件包提供
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MagnetSearch',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='magent/assets/icon.ico',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='MagnetSearch',
)
