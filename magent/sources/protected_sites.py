"""受 JS/Cloudflare 保护的中文站点适配器。

2026-12 复测：两站均被反爬挡住（heimacili.org → Cloudflare「Just a moment」，
btmovi.cyou → 403），普通 HTTP 与无头渲染都拿不到结果。
**默认关闭**：否则每次「全部源」搜索都要为它们白等一个完整超时
（RotatingSiteSource 会串行尝试入口域 + 最多 5 个轮换域名）。
站点恢复后可在设置里勾选启用；命名的括号后缀用于区分同名的主源。
"""
from __future__ import annotations

from .rotating import RotatingSiteSource


class HeimaciliSource(RotatingSiteSource):
    id = "heimacili"
    name = "黑马磁力(镜像)"
    enabled_by_default = False
    entry = "https://heimacili.org"
    fallback_domains = ("https://heimacili.org",)
    site_url = "https://heimacili.org"
    probe_url = "https://heimacili.org/"
    probe_marker = "黑马磁力"


class BtmoviSource(RotatingSiteSource):
    id = "btmovi"
    name = "磁力蜘蛛"
    enabled_by_default = False
    entry = "https://btmovi.cyou"
    fallback_domains = ("https://btmovi.cyou",)
    site_url = "https://btmovi.cyou"
    probe_url = "https://btmovi.cyou/"
    probe_marker = "磁力蜘蛛"
