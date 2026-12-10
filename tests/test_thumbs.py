import json
from unittest.mock import patch

from magent import thumbs


def test_clean_title_releases():
    assert thumbs.clean_title(
        "Breaking.Bad.S01E01.720p.HDTV.x264-Group.mkv") == "Breaking Bad"
    assert thumbs.clean_title(
        "权力的游戏 Game.of.Thrones.Season.8.1080p.BluRay.x265") == "权力的游戏 Game of Thrones"
    assert thumbs.clean_title(
        "[SubGroup] 流浪地球.2019.1080p.BluRay [国语中字]") == "流浪地球"
    assert thumbs.clean_title("星际穿越") == "星际穿越"  # 纯标题原样透传
    assert thumbs.clean_title("1080p.x264.mkv") == ""


TVMAZE_JSON = json.dumps([
    {"show": {"name": "Breaking Bad", "image": {"medium": "https://static.tvmaze.com/x.jpg"}}},
])
IMG_BYTES = b"\xff\xd8\xff\xe0" + b"fakejpegdata" * 100  # 带真实 JPEG 魔数


def test_get_thumb_flow(tmp_path, monkeypatch):
    monkeypatch.setattr(thumbs, "CACHE_DIR", tmp_path)
    thumbs._memory.clear()
    with patch.object(thumbs.SearchSource, "_http_get", return_value=TVMAZE_JSON), \
         patch.object(thumbs.SearchSource, "http_get_bytes", return_value=IMG_BYTES):
        path = thumbs.get_thumb("Breaking.Bad.S01E01.720p.HDTV.x264")
    assert path and __import__("os").path.exists(path)
    assert (__import__("os").path.getsize(path)) == len(IMG_BYTES)
    # 二次调用命中磁盘缓存（不再发请求）
    with patch.object(thumbs.SearchSource, "_http_get", side_effect=AssertionError), \
         patch.object(thumbs.SearchSource, "http_get_bytes", side_effect=AssertionError):
        assert thumbs.get_thumb("Breaking.Bad.S01E01.720p.HDTV.x264") == path


def test_get_thumb_no_match(tmp_path, monkeypatch):
    monkeypatch.setattr(thumbs, "CACHE_DIR", tmp_path)
    thumbs._memory.clear()
    with patch.object(thumbs.SearchSource, "_http_get", return_value="[]"):
        assert thumbs.get_thumb("完全不存在的剧集xyzzy") is None


WHATSLink_JSON = json.dumps({
    "error": "", "type": "FOLDER", "name": "Sintel", "size": 129302391, "count": 2,
    "screenshots": [{"time": 0, "screenshot": "https://whatslink.info/image/abc"}],
})


def test_whatslink_by_infohash(tmp_path, monkeypatch):
    monkeypatch.setattr(thumbs, "CACHE_DIR", tmp_path)
    thumbs._memory.clear()
    with patch.object(thumbs.SearchSource, "_http_get", return_value=WHATSLink_JSON) as m, \
         patch.object(thumbs.SearchSource, "http_get_bytes", return_value=IMG_BYTES):
        ih = "08ada5a7a6183aae1e09d831df6748d566095a10"
        path = thumbs.get_thumb("随便什么名字", infohash=ih)
    assert path and __import__("os").path.exists(path)
    assert ih in m.call_args[0][0]  # API 用的是 infohash 而非名称


def test_whatslink_unknown_falls_back_to_name(tmp_path, monkeypatch):
    monkeypatch.setattr(thumbs, "CACHE_DIR", tmp_path)
    thumbs._memory.clear()
    unknown = json.dumps({"type": "UNKNOWN", "screenshots": None})
    with patch.object(thumbs.SearchSource, "_http_get", side_effect=[unknown, "[]"]):
        assert thumbs.get_thumb("完全不存在xyzzy", infohash="ab" * 20) is None


def test_get_thumb_never_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(thumbs, "CACHE_DIR", tmp_path)
    thumbs._memory.clear()
    with patch.object(thumbs.SearchSource, "_http_get", side_effect=ConnectionError("x")):
        assert thumbs.get_thumb("Breaking Bad") is None
    assert thumbs.get_thumb("") is None
    assert thumbs.get_thumb("ab") is None  # 过短标题不查询
