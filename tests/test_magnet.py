from magent import magnet


def test_parse_hex():
    ih = "0123456789abcdef0123456789abcdef01234567"
    m = magnet.parse(f"magnet:?xt=urn:btih:{ih}&dn=Test&xl=123&tr=udp%3A%2F%2Ft.example%2Fann")
    assert m["infohash"] == ih
    assert m["dn"] == "Test"
    assert m["xl"] == 123
    assert m["tr"] == ["udp://t.example/ann"]


def test_parse_base32():
    # base32 编码的 20 字节 infohash
    import base64
    raw = bytes(range(20))
    b32 = base64.b32encode(raw).decode()
    m = magnet.parse(f"magnet:?xt=urn:btih:{b32}")
    assert m["infohash"] == raw.hex()


def test_parse_v2_btmh():
    m = magnet.parse("magnet:?xt=urn:btmh:2200" + "ab" * 32)
    assert m["infohash"] is None
    assert m["btmh"] == "2200" + "ab" * 32


def test_invalid_returns_none():
    for bad in ("", "http://x", "magnet:?dn=onlyname",
                "magnet:?xt=urn:btih:xyz", "magnet:?xt=urn:btih:" + "g" * 40):
        assert magnet.parse(bad) is None


def test_build_roundtrip():
    ih = "0123456789abcdef0123456789abcdef01234567"
    link = magnet.build(ih, "纪录片 蓝光原盘.mkv")
    m = magnet.parse(link)
    assert m["infohash"] == ih
    assert m["dn"] == "纪录片 蓝光原盘.mkv"
