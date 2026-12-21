"""KRPC 协议消息构造/解析（BEP-5）与 compact 节点编解码（仅 IPv4）。"""
from __future__ import annotations

import itertools
import socket

from .bencode import bdecode, bencode

_tid = itertools.count(1)


def new_tid() -> bytes:
    n = next(_tid) & 0xFFFF
    return bytes(((n >> 8) & 0xFF, n & 0xFF))


def make_query(q: str, my_id: bytes, tid: bytes | None = None, **args) -> bytes:
    a = {"id": my_id}
    a.update(args)
    return bencode({"t": tid if tid is not None else new_tid(), "y": "q", "q": q, "a": a})


def make_response(tid: bytes, **r) -> bytes:
    return bencode({"t": tid, "y": "r", "r": r})


def make_error(tid: bytes, code: int, msg: str) -> bytes:
    return bencode({"t": tid, "y": "e", "e": [code, msg]})


def decode_packet(data: bytes) -> dict | None:
    """解析并校验 KRPC 包；任何畸形输入返回 None（调用方直接丢弃）。"""
    try:
        msg = bdecode(data)
    except (ValueError, TypeError):
        return None
    if not isinstance(msg, dict) or msg.get(b"y") not in (b"q", b"r", b"e"):
        return None
    if msg[b"y"] == b"q" and not isinstance(msg.get(b"a"), dict):
        return None
    if msg[b"y"] == b"r" and not isinstance(msg.get(b"r"), dict):
        return None
    return msg


def encode_nodes(nodes) -> bytes:
    """[(id_bytes(20), ip_str, port)] → 26 字节/节点的紧凑格式。"""
    out = bytearray()
    for nid, ip, port in nodes:
        out += nid + socket.inet_aton(ip) + int(port).to_bytes(2, "big")
    return bytes(out)


def decode_nodes(blob) -> list:
    """紧凑节点表 → [(id, ip, port)]；长度非 26 倍数时丢弃尾部残块。"""
    if not isinstance(blob, bytes):
        return []
    out = []
    for i in range(0, len(blob) - len(blob) % 26, 26):
        chunk = blob[i : i + 26]
        try:
            ip = socket.inet_ntoa(chunk[20:24])
            port = int.from_bytes(chunk[24:26], "big")
            if port:
                out.append((chunk[:20], ip, port))
        except OSError:
            continue
    return out
