"""第二轮易用性：同名合并、文件列表、界面状态记忆。"""
import pytest

mw = pytest.importorskip("magent.ui.main_window")


def test_group_key_strips_version_noise():
    a = mw.group_key("The.Wandering.Earth.2019.1080p.BluRay.x264")
    b = mw.group_key("The Wandering Earth 2019 2160p WEB-DL HEVC")
    assert a == b


def test_group_rows_keeps_most_seeded():
    rows = [
        {"infohash": "a" * 40, "name": "Film.2019.720p", "seeders": 3},
        {"infohash": "b" * 40, "name": "Film 2019 1080p", "seeders": 30},
        {"infohash": "c" * 40, "name": "Other", "seeders": 1},
    ]
    out = mw.group_rows(rows)
    assert [r["infohash"][0] for r in out] == ["b", "c"]
    assert out[0]["_variants"] == 2


@pytest.fixture
def win(qapp, monkeypatch, tmp_path):
    monkeypatch.setattr(mw.MainWindow, "run_health_check", lambda self: None)
    monkeypatch.setattr(mw.config, "DB_PATH", tmp_path / "t.db")
    w = mw.MainWindow()
    yield w
    w.close()


def test_files_text_from_metadata(win):
    ih = "d" * 40
    win.storage.save_metadata(ih, "Pack", 300, [("Pack/a.mkv", 200), ("Pack/b.srt", 100)])
    t = win._files_text(ih)
    assert "a.mkv" in t and "b.srt" in t
    assert "暂无" in win._files_text("e" * 40)


def test_ui_state_roundtrip(win):
    win.order_box.setCurrentIndex(win.order_box.findData("size"))
    win.group_cb.setChecked(True)
    win._save_state()
    cfg = mw.config.load()
    assert cfg["ui_state"]["order"] == "size" and cfg["ui_state"]["group"] is True
    w2 = mw.MainWindow()
    try:
        assert w2.order_box.currentData() == "size"
        assert w2.group_cb.isChecked()
    finally:
        w2.close()
