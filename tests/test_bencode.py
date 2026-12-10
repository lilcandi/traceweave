import pytest

from magent import bencode


def test_roundtrip_basic():
    obj = {b"name": b"ubuntu-24.04.iso", b"length": 123, b"list": [1, b"a", [b"b"]]}
    assert bencode.bdecode(bencode.bencode(obj)) == obj


def test_unicode_str_roundtrip():
    obj = {b"name": "钢铁侠.4K.mkv".encode("utf-8")}
    assert bencode.bdecode(bencode.bencode(obj)) == obj


def test_int_edge_cases():
    assert bencode.bdecode(b"i0e") == 0
    assert bencode.bdecode(b"i-42e") == -42
    with pytest.raises(ValueError):
        bencode.bdecode(b"i-0e")
    with pytest.raises(ValueError):
        bencode.bdecode(b"i01e")
    with pytest.raises(ValueError):
        bencode.bdecode(b"ie")


def test_malformed_inputs_raise():
    for bad in (b"", b"d4:name", b"5:abc", b"l1:a", b"x", b"i", b"i-e", b"li1e"):
        with pytest.raises((ValueError, TypeError)):
            bencode.bdecode(bad)


def test_valid_edge_inputs():
    assert bencode.bdecode(b"de") == {}
    assert bencode.bdecode(b"le") == []
    assert bencode.bdecode(b"i9999999999999e") == 9999999999999


def test_dict_keys_sorted():
    assert bencode.bencode({b"b": 1, b"a": 2}) == b"d1:ai2e1:bi1ee"


def test_deep_nesting_rejected():
    deep = b"l" * 64 + b"e" * 64
    with pytest.raises(ValueError):
        bencode.bdecode(deep)
