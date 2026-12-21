"""eDonkey (ED2K) 网络搜索客户端：TCP 直连 eD2K 服务器检索文件索引。

背景：网页版 ed2k 搜索引擎基本已死（ed2000 关站、VeryCD 资料库下线、
simplecd 反爬死循环），活路是 eD2K 服务器网络本身——与本项目爬 BT DHT
同一思路，直连网络协议检索，无任何第三方 API。

协议要点（2026-10 依据 andrey23127/ed2k-server 开源实现 + 真实流量实测）：
- 帧：[0xE3][4B LE 长度(=1B op + payload)][op][payload]
- 登录 0x01：user_hash(16B) + speed(4B) + 标签(昵称/版本/端口)；
  服务器回 0x40 IDCHANGE 即登录成功（0x38 为欢迎语，0x05 为拒绝）
- 搜索 0x16 请求体是"搜索树"（与老 eDonkey 标签树不同，实测确定）：
  词项 = [0x01][2B LE 长度][utf-8]；AND = [0x00][0x00][左][右]
  服务器按"名称包含词项"匹配，多词即 AND
- 结果 0x33：payload 较大时整体 zlib 压缩（0x78 xx 开头，实测 16KB 起）；
  解压后 [4B 数量][每条: hash16 + id4 + port2 + 标签表][1B more 标记]
- 标签：≥0x80 新式（1 字节名），<0x80 旧式（2 字节名长）；字符串有
  紧凑长度编码（类型字节低 5 位 = 长度 1..16）
- 翻页：结果包尾字节 = 1 表示还有更多，发 0x21 请求下一批

服务器列表来自 emule-security.org 维护的官方 server.met（缓存 1 小时）。
"""
from __future__ import annotations

import json
import os
import socket
import struct
import sys
import threading
import time
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor

from . import config

PROTO_ED2K = 0xE3
OP_LOGIN = 0x01
OP_REJECT = 0x05
OP_SEARCH = 0x16
OP_SEARCH_MORE = 0x21
OP_SERVERLIST = 0x32
OP_SEARCH_RESULT = 0x33
OP_SERVER_STATUS = 0x34
OP_SERVER_MESSAGE = 0x38
OP_ID_CHANGE = 0x40
OP_SERVER_IDENT = 0x41

# 搜索树节点类型（对齐 eMule/ed2k-server 实测格式）
NODE_BOOL = 0x00
NODE_STRING = 0x01
NODE_NUMERIC64 = 0x08
OP_TREE_AND = 0x00
# 数值比较符（服务端按 FT_FILESIZE=0x02 过滤，见 ed2k-server search.rs）
CMP_GT, CMP_LT, CMP_GE, CMP_LE = 0x01, 0x02, 0x03, 0x04

# 文件条目标签名（字节名）
FT_FILENAME = 0x01
FT_FILESIZE = 0x02
FT_FILETYPE = 0x03
FT_SOURCES = 0x15
FT_COMPLETE_SOURCES = 0x21

SERVER_MET_URL = "http://upd.emule-security.org/server.met"
SERVERS_CACHE = config.DATA_DIR / "ed2k_servers.json"
SERVERS_TTL = 3600.0

# 兜底服务器（server.met 拉不到时用；均为 2026-10 实测响应登录的站）
DEFAULT_SERVERS = [
    ("176.123.5.89", 4725), ("85.17.116.222", 6082), ("91.208.162.87", 4232),
    ("77.42.68.79", 4232), ("91.208.162.182", 4232), ("193.187.90.12", 4661),
]

_CLIENT_HASH = os.urandom(16)  # 进程级固定客户端标识


# ---------- 外部客户端探测（第二阶段：ed2k 转交 eMule/aMule，不自研协议栈） ----------

def has_ed2k_handler() -> bool:
    """探测本机是否已关联 ed2k:// 协议（eMule 安装后通常会注册该协议）。

    结论见 RESEARCH_v2_builtin_downloader.md §2：没有成熟可内置的开源 ed2k
    下载库，本软件不自研文件传输协议，只负责检测 + 转交。
    当前仅 Windows 下读注册表 HKCU/HKCR\\ed2k 判断；其他平台没有低成本的
    通用探测方式，保守返回 True，交给 QDesktopServices.openUrl 的返回值
    兜底判断是否真的打开成功。
    """
    if sys.platform != "win32":
        return True
    try:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"ed2k\shell\open\command"):
                return True
        except OSError:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Classes\ed2k\shell\open\command"):
                return True
    except OSError:
        return False


# ---------- 帧与标签 ----------

def frame(op: int, payload: bytes = b"") -> bytes:
    return struct.pack("<BI", PROTO_ED2K, len(payload) + 1) + bytes([op]) + payload


def read_frame(sock: socket.socket, timeout: float) -> bytes | None:
    """读一个完整帧，返回 payload（含 op 字节）；超时返回 b""，对端关闭返回 None。"""
    sock.settimeout(timeout)
    try:
        hdr = b""
        while len(hdr) < 5:
            chunk = sock.recv(5 - len(hdr))
            if not chunk:
                return None
            hdr += chunk
        _proto, length = struct.unpack("<BI", hdr)
        if length < 1 or length > 4 * 1024 * 1024:
            raise OSError(f"异常帧长度 {length}")
        payload = b""
        while len(payload) < length:
            chunk = sock.recv(min(65536, length - len(payload)))
            if not chunk:
                return None
            payload += chunk
        return payload
    except socket.timeout:
        return b""


def parse_tag(data: bytes, i: int) -> tuple[tuple, int]:
    """eD2K 标签（新旧两种编码）→ ((名, 值), 新偏移)。未知类型/截断抛 ValueError。"""
    t = data[i]
    i += 1
    if t & 0x80:  # 新式：1 字节名
        name = data[i]
        i += 1
        low = t & 0x7F
        if 0x11 <= low <= 0x20:      # 紧凑字符串（长度 1..16 写进类型字节）
            n = low - 0x10
            if i + n > len(data):
                raise ValueError("compact string truncated")
            v = data[i:i + n].decode("utf-8", "replace")
            i += n
        elif low == 0x01:
            if i + 16 > len(data):
                raise ValueError("hash truncated")
            v = data[i:i + 16].hex(); i += 16
        elif low == 0x02:
            slen = struct.unpack_from("<H", data, i)[0]; i += 2
            if i + slen > len(data):
                raise ValueError("string truncated")
            v = data[i:i + slen].decode("utf-8", "replace"); i += slen
        elif low == 0x03:
            if i + 4 > len(data):
                raise ValueError("u32 truncated")
            v = struct.unpack_from("<I", data, i)[0]; i += 4
        elif low == 0x04:
            if i + 4 > len(data):
                raise ValueError("float truncated")
            v = struct.unpack_from("<f", data, i)[0]; i += 4
        elif low == 0x05: v = bool(data[i]); i += 1
        elif low == 0x07:
            blen = struct.unpack_from("<I", data, i)[0]; i += 4
            if i + blen > len(data):
                raise ValueError("blob truncated")
            v = data[i:i + blen]; i += blen
        elif low == 0x08:
            if i + 2 > len(data):
                raise ValueError("u16 truncated")
            v = struct.unpack_from("<H", data, i)[0]; i += 2
        elif low == 0x09: v = data[i]; i += 1
        elif low == 0x0B:
            if i + 8 > len(data):
                raise ValueError("u64 truncated")
            v = struct.unpack_from("<Q", data, i)[0]; i += 8
        else:
            raise ValueError(f"tag type {t:#x}")
        return (name, v), i
    # 旧式：2 字节名长
    nlen = struct.unpack_from("<H", data, i)[0]
    i += 2
    name = data[i:i + nlen]; i += nlen
    if t == 0x01:
        if i + 16 > len(data):
            raise ValueError("hash truncated")
        v = data[i:i + 16].hex(); i += 16
    elif t == 0x02:
        slen = struct.unpack_from("<H", data, i)[0]; i += 2
        if i + slen > len(data):
            raise ValueError("string truncated")
        v = data[i:i + slen].decode("utf-8", "replace"); i += slen
    elif t == 0x03:
        if i + 4 > len(data):
            raise ValueError("u32 truncated")
        v = struct.unpack_from("<I", data, i)[0]; i += 4
    elif t == 0x04:
        if i + 4 > len(data):
            raise ValueError("float truncated")
        v = struct.unpack_from("<f", data, i)[0]; i += 4
    elif t == 0x05: v = bool(data[i]); i += 1
    elif t == 0x07:
        blen = struct.unpack_from("<I", data, i)[0]; i += 4
        if i + blen > len(data):
            raise ValueError("blob truncated")
        v = data[i:i + blen]; i += blen
    elif t == 0x08:
        if i + 2 > len(data):
            raise ValueError("u16 truncated")
        v = struct.unpack_from("<H", data, i)[0]; i += 2
    elif t == 0x09: v = data[i]; i += 1
    elif t == 0x0B:
        if i + 8 > len(data):
            raise ValueError("u64 truncated")
        v = struct.unpack_from("<Q", data, i)[0]; i += 8
    else:
        raise ValueError(f"old tag type {t:#x}")
    key = name[0] if len(name) == 1 and name[0] < 0x20 else \
        name.decode("latin1", "replace")
    return (key, v), i


def parse_search_results(payload: bytes) -> tuple[list[dict], bool]:
    """0x33 payload → (条目列表, 是否还有更多)。大包整体 zlib 压缩（78 xx 开头）。"""
    if payload[:1] == b"\x78":
        try:
            payload = zlib.decompress(payload)
        except zlib.error:
            return [], False  # 压缩流损坏：按 0 结果处理，绝不让异常外溢
    if len(payload) < 5:
        return [], False
    count = struct.unpack_from("<I", payload, 0)[0]
    i = 4
    entries: list[dict] = []
    for _ in range(min(count, 1000)):
        if i + 22 > len(payload):
            break
        fhash = payload[i:i + 16].hex()
        i += 16
        i += 4 + 2  # 源 id/端口：对搜索无意义，跳过
        try:
            ntags = struct.unpack_from("<I", payload, i)[0]
            i += 4
            tags = {}
            for _ in range(ntags):
                (name, v), i = parse_tag(payload, i)
                tags[name] = v
        except (ValueError, IndexError, struct.error):
            break
        entries.append({
            "hash": fhash,
            "name": tags.get(FT_FILENAME, ""),
            "size": int(tags.get(FT_FILESIZE, 0) or 0),
            "type": tags.get(FT_FILETYPE, ""),
            "sources": int(tags.get(FT_SOURCES, 0) or 0),
            "complete": int(tags.get(FT_COMPLETE_SOURCES, 0) or 0),
        })
    has_more = bool(payload[i]) if i < len(payload) else False
    return entries, has_more


def build_query(query: str, min_size: int = 0, max_size: int = 0) -> bytes:
    """关键词 + 大小范围 → 搜索树。

    多词 AND（服务器按"名称包含词"匹配）；min/max_size（字节，0=不限）作为
    数值节点下推给服务器过滤（FT_FILESIZE=0x02，>=/<=），纯大小搜索用
    通配词 "*"（eMule 语义，匹配全部文件名）。
    """
    terms = [t for t in (w.strip() for w in query.split()) if t]
    if not terms and not (min_size or max_size):
        raise ValueError("empty query")
    tree = node_term(terms[0]) if terms else node_term("*")
    for t in terms[1:]:
        tree = bytes([NODE_BOOL, OP_TREE_AND]) + tree + node_term(t)
    if min_size > 0:
        tree = bytes([NODE_BOOL, OP_TREE_AND]) + tree + node_size(min_size, CMP_GE)
    if max_size > 0:
        tree = bytes([NODE_BOOL, OP_TREE_AND]) + tree + node_size(max_size, CMP_LE)
    return tree


def node_term(term: str) -> bytes:
    b = term.encode("utf-8")
    return bytes([NODE_STRING]) + struct.pack("<H", len(b)) + b


def node_size(value: int, cmp_op: int) -> bytes:
    """数值节点：[0x08][8B LE 值][比较符][2B 名长=1][FT_FILESIZE]。"""
    return (bytes([NODE_NUMERIC64]) + struct.pack("<Q", int(value))
            + bytes([cmp_op]) + struct.pack("<H", 1) + bytes([FT_FILESIZE]))


def ed2k_link(name: str, size: int, fhash: str) -> str:
    """构造可被 eMule/迅雷/115 直接使用的 ed2k 链接。"""
    from urllib.parse import quote
    return f"ed2k://|file|{quote(name)}|{int(size)}|{fhash.upper()}|/"


# ---------- 服务器列表 ----------

def fetch_servers(force: bool = False, timeout: float = 10.0) -> list[tuple[str, int]]:
    """官方 server.met → [(ip, port)]，按用户数降序；缓存 1 小时。"""
    if not force and SERVERS_CACHE.exists():
        try:
            data = json.loads(SERVERS_CACHE.read_text(encoding="utf-8"))
            if time.time() - data.get("ts", 0) < SERVERS_TTL and data.get("servers"):
                return [(s["ip"], s["port"]) for s in data["servers"]]
        except (ValueError, OSError, KeyError):
            pass
    servers: list[tuple[str, int]] = []
    try:
        req = urllib.request.Request(SERVER_MET_URL,
                                     headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            met = r.read()
        servers = _parse_server_met(met)
    except OSError:
        pass
    if not servers:
        servers = list(DEFAULT_SERVERS)
    else:
        try:
            config.ensure_dirs()
            SERVERS_CACHE.write_text(json.dumps({
                "ts": time.time(),
                "servers": [{"ip": ip, "port": p} for ip, p in servers],
            }), encoding="utf-8")
        except OSError:
            pass
    return servers


def _parse_server_met(met: bytes) -> list[tuple[str, int]]:
    """二进制 server.met（e0 0c 头）→ [(ip, port)]，按用户数降序。"""
    if len(met) < 5 or met[0] != 0xE0:
        raise ValueError("not a server.met")
    count = struct.unpack_from("<I", met, 1)[0]
    i = 5
    out: list[tuple[int, dict]] = []
    for _ in range(count):
        if i + 10 > len(met):
            break
        ip_int = struct.unpack_from("<I", met, i)[0]
        i += 4
        port = struct.unpack_from("<H", met, i)[0]
        i += 2
        ntags = struct.unpack_from("<I", met, i)[0]
        i += 4
        users = 0
        for _ in range(ntags):
            if i >= len(met):
                break
            t = met[i]
            i += 1
            name, val = None, 0
            if 0x80 <= t <= 0x8F:  # 特殊数值标签：1 字节名
                name = bytes([met[i]])
                i += 1
                size = {0x80: 1, 0x81: 2, 0x82: 4, 0x83: 8}.get(t, 0)
                val = int.from_bytes(met[i:i + size], "little")
                i += size
            else:  # 常规标签：2 字节名长
                nlen = struct.unpack_from("<H", met, i)[0]
                name = met[i:i + nlen]
                i += 2 + nlen
                if t == 0x02:
                    slen = struct.unpack_from("<H", met, i)[0]
                    i += 2
                    val = met[i:i + slen].decode("utf-8", "replace")
                    i += slen
                elif t == 0x03:
                    val = struct.unpack_from("<I", met, i)[0]; i += 4
                elif t == 0x09:
                    val = met[i]; i += 1
                elif t == 0x0B:
                    val = struct.unpack_from("<Q", met, i)[0]; i += 8
            if name == b"users":
                users = val
        if ip_int and (ip_int >> 24) != 0:  # 过滤空地址（纯 IPv6 服务器）
            out.append((users, (socket.inet_ntoa(struct.pack("<I", ip_int)), port)))
    return [sp for _, sp in sorted(out, key=lambda x: -x[0])]


# ---------- 服务器会话搜索 ----------

def _login(sock: socket.socket, timeout: float) -> bool:
    sock.sendall(frame(OP_LOGIN,
                       _CLIENT_HASH + struct.pack("<I", 0x10)
                       + struct.pack("<BH", 0x02, 1) + bytes([0x01])
                       + struct.pack("<H", 6) + b"magent"
                       + struct.pack("<BH", 0x03, 1) + bytes([0x11])
                       + struct.pack("<I", 0x3C)
                       + struct.pack("<BH", 0x03, 1) + bytes([0x0F])
                       + struct.pack("<I", 4661)))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        payload = read_frame(sock, 3.0)
        if payload is None:
            return False  # 对端关闭
        if not payload:
            continue
        op = payload[0]
        if op == OP_ID_CHANGE:
            return True
        if op == OP_REJECT:
            return False
        # 0x38 欢迎语 / 0x34 状态 / 0x41 识别：忽略
    return False


def _server_search(server: tuple[str, int], query: bytes, timeout: float,
                   max_results: int, out: list, lock: threading.Lock,
                   server_names: dict) -> None:
    """单服务器会话：登录 → 搜索 → 收结果（自动多包 + 一轮 more）。"""
    ip, port = server
    name = server_names.get(server, f"{ip}:{port}")
    try:
        sock = socket.create_connection((ip, port), timeout=timeout)
    except OSError:
        return
    try:
        if not _login(sock, timeout):
            return
        sock.sendall(frame(OP_SEARCH, query))
        deadline = time.monotonic() + timeout
        got_more = True
        rounds = 0
        while time.monotonic() < deadline and rounds < 4 and len(out) < max_results:
            payload = read_frame(sock, 3.0)
            if payload is None:
                break
            if not payload:
                if rounds and not got_more:
                    break
                continue
            if payload[0] == OP_SEARCH_RESULT:
                entries, has_more = parse_search_results(payload[1:])
                with lock:
                    for e in entries:
                        e["server"] = name
                        out.append(e)
                rounds += 1
                if has_more and rounds < 4 and len(out) < max_results:
                    sock.sendall(frame(OP_SEARCH_MORE))
                    got_more = True
                else:
                    got_more = False
            # 其它 op 忽略
    except OSError:
        pass
    finally:
        try:
            sock.close()
        except OSError:
            pass


def search(query: str, timeout: float = 15.0, max_results: int = 400,
           max_servers: int = 8, servers: list | None = None,
           min_size: int = 0, max_size: int = 0) -> list[dict]:
    """eD2K 网络搜索：并行连多台服务器聚合结果，按 hash 去重、来源数降序。

    min/max_size（字节，0=不限）下推给服务器过滤，省流量且结果更准。
    任何网络问题都转化为返回已获得的部分结果（绝不抛异常给 UI）。
    """
    q = (query or "").strip()
    if not q and not (min_size or max_size):
        return []
    try:
        tree = build_query(q, min_size=min_size, max_size=max_size)
    except ValueError:
        return []
    if servers is None:
        servers = fetch_servers()[:max_servers]
    if not servers:
        return []
    names = {s: s[1] for s in servers}
    # 给每台服务器取可读名（从缓存里带出来；没有就用地址）
    try:
        cached = json.loads(SERVERS_CACHE.read_text(encoding="utf-8")) \
            if SERVERS_CACHE.exists() else {}
        for s in cached.get("named", []):
            key = (s.get("ip"), s.get("port"))
            if key in names:
                names[key] = s.get("name") or names[key]
    except (ValueError, OSError, KeyError):
        pass

    out: list[dict] = []
    lock = threading.Lock()
    with ThreadPoolExecutor(max_workers=min(len(servers), max_servers),
                            thread_name_prefix="ed2k") as pool:
        futures = []
        for srv in servers:
            futures.append(pool.submit(_server_search, srv, tree, timeout,
                                       max_results, out, lock, names))
        for f in futures:
            f.result()

    # 去重（同名同大小同 hash 视为一条），来源数多的优先；
    # 大小约束客户端再滤一遍：数值节点虽已下推服务器，但个别服务器
    # （无关键词的纯大小查询、或旧版 eserver）不落实约束，这里兜底保证正确
    best: dict[str, dict] = {}
    for e in out:
        if not e["name"] or not e["hash"]:
            continue
        if min_size and e["size"] < min_size:
            continue
        if max_size and e["size"] > max_size:
            continue
        old = best.get(e["hash"])
        if old is None or e["sources"] > old["sources"]:
            best[e["hash"]] = e
    results = sorted(best.values(), key=lambda x: -x["sources"])
    return results[:max_results]
