"""Bencode 编解码（BEP-3），纯标准库实现。

输入数据来自不可信的 DHT/peer 网络，解码全程做严格校验，
畸形输入一律抛 ValueError，绝不越界读取。
"""
from __future__ import annotations

_MAX_DEPTH = 32
_MAX_STR = 4 * 1024 * 1024  # 单个字符串上限 4MB，防巨型包


def bdecode(data: bytes):
    value, i = _decode(data, 0, 0)
    if i != len(data):
        raise ValueError(f"trailing bytes at offset {i}")
    return value


def _decode(data: bytes, i: int, depth: int):
    if depth > _MAX_DEPTH:
        raise ValueError("nesting too deep")
    if i >= len(data):
        raise ValueError("unexpected end of data")
    c = data[i : i + 1]

    if c == b"i":
        j = data.find(b"e", i)
        if j < 0:
            raise ValueError("unterminated integer")
        s = data[i + 1 : j]
        if s in (b"", b"-") or s == b"-0" or (s.startswith(b"0") and len(s) > 1):
            raise ValueError("malformed integer")
        return int(s), j + 1

    if c == b"l":
        i += 1
        out = []
        while data[i : i + 1] != b"e":
            v, i = _decode(data, i, depth + 1)
            out.append(v)
        return out, i + 1

    if c == b"d":
        i += 1
        out = {}
        while data[i : i + 1] != b"e":
            k, i = _decode(data, i, depth + 1)
            v, i = _decode(data, i, depth + 1)
            if not isinstance(k, bytes):
                raise ValueError("dict key must be bytes")
            out[k] = v
        return out, i + 1

    if c.isdigit():
        j = data.find(b":", i)
        if j < 0:
            raise ValueError("missing colon in string")
        n = int(data[i:j])
        if n < 0 or n > _MAX_STR or j + 1 + n > len(data):
            raise ValueError("bad string length")
        return data[j + 1 : j + 1 + n], j + 1 + n

    raise ValueError(f"bad token {c!r} at offset {i}")


def bencode(obj) -> bytes:
    out = bytearray()
    _encode(obj, out, 0)
    return bytes(out)


def _encode(obj, out: bytearray, depth: int) -> None:
    if depth > _MAX_DEPTH:
        raise ValueError("nesting too deep")
    if isinstance(obj, bool):
        raise TypeError("bool is not bencodable")
    if isinstance(obj, int):
        out += b"i" + str(obj).encode() + b"e"
    elif isinstance(obj, bytes):
        out += str(len(obj)).encode() + b":" + obj
    elif isinstance(obj, str):
        b = obj.encode("utf-8")
        out += str(len(b)).encode() + b":" + b
    elif isinstance(obj, list):
        out += b"l"
        for v in obj:
            _encode(v, out, depth + 1)
        out += b"e"
    elif isinstance(obj, dict):
        out += b"d"
        items = []
        for k, v in obj.items():
            kb = k if isinstance(k, bytes) else str(k).encode("utf-8")
            items.append((kb, v))
        for kb, v in sorted(items):
            out += str(len(kb)).encode() + b":" + kb
            _encode(v, out, depth + 1)
        out += b"e"
    else:
        raise TypeError(f"cannot bencode {type(obj)!r}")
