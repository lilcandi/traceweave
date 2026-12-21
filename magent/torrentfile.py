""".torrent 文件直接导入（K-1）：复用 bencode.py，不走 DHT/libtorrent 流程。

标准 BT infohash 算法：取种子字典的 info 子字典，重新 bencode 编码后
SHA1。bencode 字典按 key 排序编码是规范要求，只要原始 .torrent 文件遵循
规范，解码再编码能还原出与原始种子一致的字节序列，因此 SHA1 结果与
“真正”的 infohash 一致（无需保留原始字节偏移）。
"""
from __future__ import annotations

import hashlib

from . import bencode as _bencode


def parse(data: bytes) -> dict | None:
    """解析 .torrent 文件内容。

    返回 {"infohash": 40位hex, "name": str, "total_size": int,
          "files": [(路径, 大小), ...]}；解析失败返回 None。
    """
    try:
        meta = _bencode.bdecode(data)
    except (ValueError, IndexError):
        return None
    if not isinstance(meta, dict):
        return None
    info = meta.get(b"info")
    if not isinstance(info, dict):
        return None
    try:
        infohash = hashlib.sha1(_bencode.bencode(info)).hexdigest()
    except (TypeError, ValueError):
        return None

    name_raw = info.get(b"name") or b""
    name = (name_raw.decode("utf-8", "replace")
            if isinstance(name_raw, bytes) else str(name_raw))

    files: list[tuple[str, int]] = []
    raw_files = info.get(b"files")
    if isinstance(raw_files, list):
        for f in raw_files:
            if not isinstance(f, dict):
                continue
            try:
                length = int(f.get(b"length") or 0)
            except (TypeError, ValueError):
                length = 0
            parts = f.get(b"path") or []
            path = "/".join(
                p.decode("utf-8", "replace") if isinstance(p, bytes) else str(p)
                for p in parts
            )
            files.append((path or name, length))
        total_size = sum(sz for _, sz in files)
    else:
        try:
            total_size = int(info.get(b"length") or 0)
        except (TypeError, ValueError):
            total_size = 0
        files = [(name, total_size)] if name else []

    return {
        "infohash": infohash,
        "name": name,
        "total_size": total_size,
        "files": files,
    }
