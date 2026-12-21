"""DHT 升级回归：路由表持久化 + BEP-51 主动采样。"""
import time

from magent.dht.spider import RoutingTable, Spider
from magent import krpc


def test_routing_table_save_load(tmp_path):
    path = tmp_path / "routing_table.json"
    rt = RoutingTable(100)
    nid1 = bytes(range(20))
    nid2 = bytes(range(20, 40))
    rt.add(nid1, ("1.2.3.4", 6881))
    rt.add(nid2, ("5.6.7.8", 51413))
    rt.save(path)
    assert path.exists()

    rt2 = RoutingTable(100)
    loaded = rt2.load(path)
    assert loaded == 2
    assert len(rt2) == 2
    assert dict(rt2.closest(nid1, k=1))[nid1] == ("1.2.3.4", 6881)


def test_routing_table_load_skips_malformed(tmp_path):
    path = tmp_path / "routing_table.json"
    # 损坏的 node_id 长度、非法端口、非列表项都应被跳过
    path.write_text('[["00", "1.2.3.4", 6881, 1], ["' + "00" * 20 +
                    '", "1.2.3.4", 99999, 1], "garbage"]', encoding="utf-8")
    rt = RoutingTable(100)
    assert rt.load(path) == 0


def test_bep51_sample_response_parsing():
    """BEP-51 响应里的 samples（20 字节二进制 hash）应被采集。"""
    import queue
    import threading

    q = queue.Queue()
    stats = {}
    s = Spider({}, q, stats, threading.Event())
    tid = krpc.new_tid()
    s._sample_tids[tid] = time.monotonic()
    h1 = bytes(range(20))
    h2 = bytes(range(20, 40))
    resp = krpc.decode_packet(krpc.make_response(
        tid, id=bytes(20), interval=100, nodes=b"", samples=h1 + h2))
    s._on_response(resp, ("1.2.3.4", 6881))
    assert stats.get("sample_hashes") == 2
    assert q.qsize() == 2
    assert q.get_nowait() == h1.hex()
    assert q.get_nowait() == h2.hex()
    assert tid not in s._sample_tids


def test_bep51_disabled_by_config():
    import queue
    import threading
    s = Spider({"bep51_sampling": False}, queue.Queue(), {}, threading.Event())
    assert s._sample_enabled is False
