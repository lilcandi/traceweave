"""易用性功能回归：结果内筛选、收藏夹、热度排序。"""
import pytest

mw = pytest.importorskip("magent.ui.main_window")


@pytest.fixture
def win(qapp, monkeypatch, tmp_path):
    monkeypatch.setattr(mw.MainWindow, "run_health_check", lambda self: None)
    monkeypatch.setattr(mw.config, "DB_PATH", tmp_path / "t.db")
    w = mw.MainWindow()
    yield w
    w.close()


def _rows():
    return [
        {"infohash": "a" * 40, "name": "Movie 1080p CAM", "seeders": 5},
        {"infohash": "b" * 40, "name": "Movie 1080p BluRay", "seeders": 9},
        {"infohash": "c" * 40, "name": "Movie 720p", "seeders": None},
    ]


def test_text_filter_include_exclude(win):
    # K-7：筛选框改为防抖（停止输入 200ms 后才渲染），测试里直接手动触发
    # 一次 timeout 信号，等价于"等够了防抖间隔"，不必真的等待真实时间。
    win._merged = _rows()
    win.filter_edit.setText("1080P -cam")
    win._filter_timer.timeout.emit()
    assert [r["name"] for r in win.model.rows] == ["Movie 1080p BluRay"]
    win.filter_edit.clear()
    win._filter_timer.timeout.emit()
    assert len(win.model.rows) == 3


def test_sort_by_seeders(win):
    win._merged = _rows()
    win.order_box.setCurrentIndex(win.order_box.findData("seeders"))
    win._sort_merged()
    assert [r["seeders"] for r in win._merged] == [9, 5, None]


def test_favorites_roundtrip(win):
    r = _rows()[1]
    win._set_fav([r], True)
    assert r["infohash"] in win.storage.favorite_set()
    win.source_box.setCurrentIndex(win.source_box.findData(mw.FAV_KEY))
    win.do_search()
    assert [x["infohash"] for x in win.model.rows] == [r["infohash"]]
    win._set_fav([r], False)
    assert not win.storage.favorite_set()
