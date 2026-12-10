"""DHT 混合模式爬虫：被动嗅探 + 主动路由表爬取（BEP-5）。

实现说明：单线程阻塞 socket + select 超时节流。
特意不使用 asyncio——Windows Proactor 事件循环在 UDP 高收发负载下
timer 会被 I/O 完成事件提前唤醒，导致 asyncio.sleep 限速完全失效
（本机实测 47000 iters/s）；阻塞式墙时钟门控不受该缺陷影响。
"""
from __future__ import annotations

import heapq
import itertools
import os
import queue
import random
import select
import socket
import threading
import time
from collections import OrderedDict

from .. import krpc

BOOTSTRAP_NODES = [
    ("router.bittorrent.com", 6881),
    ("dht.transmissionbt.com", 6881),
    ("router.utorrent.com", 6881),
    ("router.bitcomet.com", 6881),
    ("dht.libtorrent.org", 25401),
]
_K = 8
_SEEN_CAP = 200_000
_RECV_BUF = 8192
_RECV_BURST = 64  # 单次 select 唤醒最多读包数，读完让出控制权继续限速


def resolve_routers() -> list:
    """bootstrap 主机名 → [(ip, port)]；UDP 发包目标必须是已解析的 IP。"""
    out = []
    for host, port in BOOTSTRAP_NODES:
        try:
            infos = socket.getaddrinfo(host, port, family=socket.AF_INET,
                                       type=socket.SOCK_DGRAM)
            out.append(infos[0][4][:2])
        except OSError:
            continue
    return out


class RoutingTable:
    """简化路由表：容量上限 + LRU 淘汰。"""

    def __init__(self, limit: int):
        self._limit = limit
        self._nodes: OrderedDict = OrderedDict()  # node_id_bytes -> (addr, last_seen)

    def add(self, nid: bytes, addr) -> None:
        if not isinstance(nid, bytes) or len(nid) != 20:
            return
        self._nodes.pop(nid, None)
        self._nodes[nid] = (addr, time.monotonic())
        while len(self._nodes) > self._limit:
            self._nodes.popitem(last=False)

    def closest(self, target: bytes, k: int = _K) -> list:
        """返回 [(nid, (ip, port))]：与 target XOR 距离最近的 k 个节点。

        每个入站查询都会触发一次本调用，用 heapq.nsmallest（O(n log k)）
        替代全量排序（O(n log n)）——路由表 4096 项、每秒数百查询时差距明显。
        """
        tb = int.from_bytes(target, "big")
        top = heapq.nsmallest(
            k, self._nodes.items(),
            key=lambda kv: int.from_bytes(kv[0], "big") ^ tb)
        return [(nid, addr) for nid, (addr, _) in top]

    def random_addr(self):
        """随机取一个已知节点地址（不物化整表，islice 跳到随机位置）。"""
        n = len(self._nodes)
        if not n:
            return None
        it = itertools.islice(self._nodes.values(), random.randrange(n), None)
        _, (addr, _) = next(it)
        return addr

    def __len__(self) -> int:
        return len(self._nodes)


class Spider:
    """UDP DHT 爬虫。采集到的 infohash 经 sink 队列交给入库线程。"""

    def __init__(self, cfg: dict, sink: queue.Queue, stats: dict, stop: threading.Event):
        self.cfg = cfg
        self.sink = sink
        self.stats = stats
        self.stop = stop
        self.my_id = os.urandom(20)
        self.table = RoutingTable(int(cfg.get("routing_limit", 4096)))
        self.token = os.urandom(8)
        self._seen: set[str] = set()
        self.routers: list = resolve_routers()
        self.sock: socket.socket | None = None

    # ---------- 生命周期 ----------

    def run(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind(("0.0.0.0", int(self.cfg.get("dht_port") or 0)))
        except OSError:
            sock.bind(("0.0.0.0", 0))
        sock.setblocking(False)
        self.sock = sock
        self.stats["listen_port"] = sock.getsockname()[1]

        pps = max(1, int(self.cfg.get("out_pps", 150)))
        interval = 1.0 / pps
        id_rotate = max(0.0, float(self.cfg.get("id_rotate_sec", 240)))
        next_send = 0.0
        last_bootstrap = 0.0
        last_rotate = time.monotonic()
        last_resolve = time.monotonic()

        while not self.stop.is_set():
            now = time.monotonic()

            # node ID 轮换：采样 DHT 键空间不同区域，放大被动嗅探覆盖面
            if id_rotate > 0 and now - last_rotate > id_rotate:
                self.my_id = os.urandom(20)
                last_rotate = now

            if now >= next_send:
                next_send = now + interval
                # 表空 5s 一次引导（重试坏 router），表满 300s 一次
                if now - last_bootstrap > (5.0 if not len(self.table) else 300.0):
                    if not self.routers and now - last_resolve > 60:
                        self.routers = resolve_routers()
                        last_resolve = now
                    if self.routers:
                        for addr in self.routers:
                            self._send_find_node(addr, os.urandom(20))
                            self.stats["sent"] = self.stats.get("sent", 0) + 1
                    last_bootstrap = now
                addr = self.table.random_addr()
                if addr:
                    self._send_find_node(addr, os.urandom(20))
                    self.stats["sent"] = self.stats.get("sent", 0) + 1

            # 在下一次发包截止前等待收包；无包则按节拍空转
            timeout = max(0.0, min(next_send - time.monotonic(), 0.05))
            try:
                r, _, _ = select.select([sock], [], [], timeout)
            except (OSError, ValueError):
                break
            if not r:
                continue
            self._recv_ready(sock)

        sock.close()

    def _recv_ready(self, sock) -> int:
        """一次 select 唤醒后尽量读干缓冲区；返回处理包数。

        原实现每轮循环只 recvfrom 一个包：高负载下每包都要多付一次
        select+recvfrom 系统调用，CPU 白白耗在 syscall 上。批量读干后
        按 _RECV_BURST 封顶，读完立刻回到限速逻辑，行为不变。
        """
        n = 0
        while n < _RECV_BURST:
            try:
                data, addr = sock.recvfrom(_RECV_BUF)
            except BlockingIOError:  # 缓冲区读干，回到 select
                break
            except (OSError, ValueError):
                break
            try:
                self.handle_packet(data, addr)
            except Exception:
                # 单包处理异常绝不能带走爬虫线程（否则爬取静默停止，
                # 只有"发包数在涨、收包计数冻结"这一种间接症状）
                self.stats["errors"] = self.stats.get("errors", 0) + 1
            n += 1
        return n

    # ---------- 收发 ----------

    def _send(self, data: bytes, addr) -> None:
        try:
            self.sock.sendto(data, addr)
        except (OSError, AttributeError):
            pass

    def _send_find_node(self, addr, target: bytes) -> None:
        self._send(krpc.make_query("find_node", self.my_id, target=target), addr)

    # ---------- 入包处理 ----------

    def handle_packet(self, data: bytes, addr) -> None:
        self.stats["recv"] = self.stats.get("recv", 0) + 1
        msg = krpc.decode_packet(data)
        if msg is None:
            self.stats["dropped"] = self.stats.get("dropped", 0) + 1
            return
        y = msg[b"y"]
        if y == b"q":
            self._on_query(msg, addr)
        elif y == b"r":
            self._on_response(msg, addr)

    def _on_query(self, msg: dict, addr) -> None:
        q = msg.get(b"q")
        a = msg[b"a"]
        tid = msg.get(b"t", b"")
        querier_id = a.get(b"id")
        if isinstance(querier_id, bytes):
            self.table.add(querier_id, addr)

        if q == b"ping":
            self._send(krpc.make_response(tid, id=self.my_id), addr)
        elif q == b"find_node":
            target = a.get(b"target")
            nodes = krpc.encode_nodes(
                [(nid, ip, p) for nid, (ip, p) in
                 self.table.closest(target if isinstance(target, bytes) else self.my_id)]
            )
            self._send(krpc.make_response(tid, id=self.my_id, nodes=nodes), addr)
        elif q == b"get_peers":
            ih = a.get(b"info_hash")
            if isinstance(ih, bytes) and len(ih) == 20:
                self._harvest(ih)
                nodes = krpc.encode_nodes(
                    [(nid, ip, p) for nid, (ip, p) in self.table.closest(ih)]
                )
                self._send(
                    krpc.make_response(tid, id=self.my_id, token=self.token, nodes=nodes),
                    addr,
                )
            else:
                self._send(krpc.make_error(tid, 203, "Protocol Error"), addr)
        elif q == b"announce_peer":
            ih = a.get(b"info_hash")
            if isinstance(ih, bytes) and len(ih) == 20:
                self._harvest(ih)
            self._send(krpc.make_response(tid, id=self.my_id), addr)
        else:
            self._send(krpc.make_error(tid, 204, "Method Unknown"), addr)

    def _on_response(self, msg: dict, addr) -> None:
        r = msg[b"r"]
        rid = r.get(b"id")
        if isinstance(rid, bytes):
            self.table.add(rid, addr)
        for nid, ip, port in krpc.decode_nodes(r.get(b"nodes")):
            self.table.add(nid, (ip, port))
        self.stats["nodes"] = len(self.table)

    # ---------- 采集 ----------

    def _harvest(self, ih: bytes) -> None:
        hexid = ih.hex()
        if hexid in self._seen:
            return
        if len(self._seen) >= _SEEN_CAP:
            self._seen.clear()  # 粗粒度裁剪：清空后重新去重
        self._seen.add(hexid)
        self.stats["infohashes"] = self.stats.get("infohashes", 0) + 1
        try:
            self.sink.put_nowait(hexid)
        except queue.Full:
            pass


def run_spider_thread(cfg: dict, sink: queue.Queue, stats: dict, stop: threading.Event) -> threading.Thread:
    t = threading.Thread(
        target=lambda: Spider(cfg, sink, stats, stop).run(),
        name="dht-spider", daemon=True,
    )
    return t
