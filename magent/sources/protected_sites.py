"""受 JS/Cloudflare 保护的中文站点适配器。"""
from __future__ import annotations

from .rotating import RotatingSiteSource


class HeimaciliSource(RotatingSiteSource):
    id = "heimacili"
    name = "黑马磁力"
    entry = "https://heimacili.org"
    fallback_domains = ("https://heimacili.org",)
    site_url = "https://heimacili.org"
    probe_url = "https://heimacili.org/"
    probe_marker = "黑马磁力"


class BtmoviSource(RotatingSiteSource):
    id = "btmovi"
    name = "磁力蜘蛛"
    entry = "https://btmovi.cyou"
    fallback_domains = ("https://btmovi.cyou",)
    site_url = "https://btmovi.cyou"
    probe_url = "https://btmovi.cyou/"
    probe_marker = "磁力蜘蛛"
