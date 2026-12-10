"""Magnet URI 解析与构造。"""
from __future__ import annotations

import base64
import re
import urllib.parse

_HEX40 = re.compile(r"^[0-9a-f]{40}$")


def parse(magnet: str) -> dict | None:
    """解析磁力链接，无有效 infohash 时返回 None。

    返回: {"infohash": 40位hex | None, "btmh": v2 multihash | None,
           "dn": 显示名 | None, "xl": 大小 | None, "tr": [tracker, ...]}
    """
    if not magnet or not magnet.strip().lower().startswith("magnet:?"):
        return None
    try:
        qs = urllib.parse.parse_qs(magnet.strip()[8:], keep_blank_values=True)
    except ValueError:
        return None

    infohash = None
    btmh = None
    for xt in qs.get("xt", []):
        xt = xt.strip().lower()
        if xt.startswith("urn:btih:"):
            raw = xt[9:]
            if _HEX40.match(raw):
                infohash = raw
            elif len(raw) == 32:
                try:
                    infohash = base64.b32decode(raw.upper()).hex()
                except Exception:
                    pass
        elif xt.startswith("urn:btmh:"):
            btmh = xt[9:]
        if infohash:
            break

    if not infohash and not btmh:
        return None

    dn = (qs.get("dn") or [None])[0]
    xl = None
    try:
        xl = int((qs.get("xl") or [""])[0])
    except ValueError:
        pass
    tr = [t for t in qs.get("tr", []) if t]
    return {"infohash": infohash, "btmh": btmh, "dn": dn, "xl": xl, "tr": tr}


def build(infohash: str, name: str | None = None, trackers: list[str] | None = None) -> str:
    """由 infohash（及可选名称/追踪器）构造标准磁力链接。"""
    parts = [f"xt=urn:btih:{infohash}"]
    if name:
        parts.append(f"dn={urllib.parse.quote(name)}")
    for t in trackers or []:
        parts.append(f"tr={urllib.parse.quote(t)}")
    return "magnet:?" + "&".join(parts)
