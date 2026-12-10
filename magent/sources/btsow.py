"""BTSOW search source with portal discovery and a fixed live-domain fallback."""
from __future__ import annotations

import re
import urllib.parse

from .base import SearchSource
from .rotating import parse_result_links

_DOMAIN = re.compile(r'https?://[a-z0-9.-]*btsow[a-z0-9.-]*(?=/|"|\'|\s|$)')
_PORTAL = "https://tellme.pw/bts"
_FALLBACK_DOMAINS = ("https://btsow.live",)


def extract_domains(portal_html: str) -> list:
    seen, out = set(), []
    for domain in _DOMAIN.findall(portal_html or ""):
        domain = domain.rstrip("/")
        if "tellme.pw" in domain or domain in seen:
            continue
        seen.add(domain)
        out.append(domain)
    return out


def _domains(source, timeout: float) -> list:
    domains = list(_FALLBACK_DOMAINS)
    try:
        domains = extract_domains(source._http_get(_PORTAL, timeout)) + domains
    except Exception:
        pass
    out, seen = [], set()
    for domain in domains:
        domain = domain.rstrip("/")
        if domain not in seen:
            seen.add(domain)
            out.append(domain)
    return out


class BtsowSource(SearchSource):
    id = "btsow"
    name = "BTSOW"
    # 2026-10 实测：门户域可达但搜索页恒空（站已死），默认关闭，恢复后可在设置里打开
    enabled_by_default = False
    site_url = "https://btsow.live"
    probe_url = "https://btsow.live/"
    probe_marker = "BTSOW"

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        from .. import sources
        domains = _domains(self, timeout)
        if sources.RUNTIME.get("headless"):
            results = self._headless_search(q, domains, timeout)
            if results:
                return results
        for domain in domains:
            try:
                page = self._http_get(
                    f"{domain}/search/{urllib.parse.quote(q, safe='')}", timeout)
            except Exception:
                continue
            results = parse_result_links(page, self.id)
            if results:
                return results
        return []

    def _headless_search(self, q: str, domains: list, timeout: float) -> list:
        from .. import headless
        for domain in domains[:3]:
            try:
                page = headless.get_html(
                    f"{domain}/search/{urllib.parse.quote(q, safe='')}",
                    timeout=timeout + 15)
            except Exception:
                continue
            results = parse_result_links(page, self.id)
            if results:
                return results
        return []
