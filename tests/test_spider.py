import queue
import threading
from unittest.mock import patch

from magent.dht.spider import _RECV_BURST, Spider


class _FakeSock:
    """按队列吐出数据，读干后抛 BlockingIOError（模拟非阻塞 UDP socket）。"""

    def __init__(self, packets):
        self._packets = list(packets)

    def recvfrom(self, bufsize):
        if not self._packets:
            raise BlockingIOError
        return self._packets.pop(0)


def _spider():
    # __init__ 会解析 bootstrap 域名，测试里 patch 掉避免真实 DNS
    with patch("magent.dht.spider.resolve_routers", return_value=[]):
        return Spider({}, queue.Queue(), {}, threading.Event())


def test_recv_ready_drains_buffer():
    spider = _spider()
    spider.sock = _FakeSock([(b"pkt-%d" % i, ("1.2.3.4", 6881)) for i in range(5)])
    seen = []
    with patch.object(spider, "handle_packet",
                      side_effect=lambda d, a: seen.append((d, a))):
        assert spider._recv_ready(spider.sock) == 5
    assert seen == [(b"pkt-%d" % i, ("1.2.3.4", 6881)) for i in range(5)]


def test_recv_ready_stops_when_drained():
    spider = _spider()
    spider.sock = _FakeSock([])
    with patch.object(spider, "handle_packet") as hp:
        assert spider._recv_ready(spider.sock) == 0
        hp.assert_not_called()


def test_recv_ready_burst_cap():
    """一次唤醒最多读 _RECV_BURST 个包，读完必须让出控制权（限速不被饿死）。"""
    spider = _spider()
    spider.sock = _FakeSock([(b"x", ("1.2.3.4", 1))] * (_RECV_BURST + 10))
    with patch.object(spider, "handle_packet") as hp:
        assert spider._recv_ready(spider.sock) == _RECV_BURST
        assert hp.call_count == _RECV_BURST
