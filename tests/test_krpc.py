from magent import krpc
from magent.bencode import bdecode


def test_query_response_roundtrip():
    my_id = bytes(range(20))
    pkt = krpc.make_query("get_peers", my_id, info_hash=bytes(20))
    msg = krpc.decode_packet(pkt)
    assert msg is not None
    assert msg[b"y"] == b"q"
    assert msg[b"q"] == b"get_peers"
    assert msg[b"a"][b"id"] == my_id

    resp = krpc.make_response(msg[b"t"], id=my_id, token=b"tok123")
    m2 = krpc.decode_packet(resp)
    assert m2[b"r"][b"token"] == b"tok123"


def test_decode_packet_rejects_garbage():
    for bad in (b"", b"\x00\x01\x02", b"hello world", b"de"):
        assert krpc.decode_packet(bad) is None


def test_nodes_compact_roundtrip():
    nodes = [(bytes(range(20)), "1.2.3.4", 6881), (bytes(range(20, 40)), "10.0.0.1", 12345)]
    blob = krpc.encode_nodes(nodes)
    assert len(blob) == 52
    out = krpc.decode_nodes(blob)
    assert [(n[0], n[1], n[2]) for n in out] == nodes


def test_decode_nodes_ignores_trailing_and_zero_port():
    blob = krpc.encode_nodes([(bytes(20), "1.2.3.4", 0)]) + b"\x01\x02"
    assert krpc.decode_nodes(blob) == []
