"""主窗口对内置下载器（v2.0）的接线测试：不启动真实 libtorrent 线程，
只验证按钮/设置对话框与内置下载器模块的接线是否正确。
"""
import pytest

mw = pytest.importorskip("magent.ui.main_window")


@pytest.fixture
def win(qapp, monkeypatch, tmp_path):
    monkeypatch.setattr(mw.MainWindow, "run_health_check", lambda self: None)
    monkeypatch.setattr(mw.config, "DB_PATH", tmp_path / "t.db")
    w = mw.MainWindow()
    yield w
    w.close()


def _add_row(win, infohash: str, name: str = "x") -> None:
    win.model.update_rows([{
        "infohash": infohash, "name": name, "total_size": 0,
        "seeders": None, "source": "dht", "discovered_at": 0,
    }])
    win.table.selectRow(0)


# ---------- 懒加载 ----------

def test_ensure_downloader_returns_none_without_libtorrent(win, monkeypatch):
    monkeypatch.setattr(mw.downloader, "HAS_LIBTORRENT", False)
    assert win._ensure_downloader() is None


def test_ensure_downloader_creates_and_starts_once(win, monkeypatch):
    created = []

    class _FakeWorker:
        def __init__(self, storage, cfg, stop):
            created.append((storage, cfg, stop))
            self.started = False

        def start(self):
            self.started = True

        def join(self, timeout=None):
            pass   # closeEvent 在测试 teardown 时会调用，fixture 的 win.close() 需要这个方法存在

    monkeypatch.setattr(mw.downloader, "HAS_LIBTORRENT", True)
    monkeypatch.setattr(mw.downloader, "DownloadWorker", _FakeWorker)
    w1 = win._ensure_downloader()
    assert isinstance(w1, _FakeWorker) and w1.started
    w2 = win._ensure_downloader()
    assert w2 is w1          # 单例，不重复创建
    assert len(created) == 1


# ---------- 加入下载队列 ----------

def test_download_builtin_selected_adds_task(win, monkeypatch):
    added = []

    class _FakeWorker:
        def add_task(self, infohash, name, save_path, seed_after_done=False):
            added.append((infohash, name, save_path, seed_after_done))
            return 1

    fake = _FakeWorker()
    monkeypatch.setattr(mw.downloader, "HAS_LIBTORRENT", True)
    monkeypatch.setattr(win, "_ensure_downloader", lambda: fake)
    ih = "f" * 40
    _add_row(win, ih, "Test.File")
    win._download_builtin_selected()
    assert len(added) == 1
    assert added[0][0] == ih
    assert "已加入内置下载队列" in win.status.text()


def test_download_builtin_selected_no_selection_is_noop(win, monkeypatch):
    monkeypatch.setattr(mw.downloader, "HAS_LIBTORRENT", True)
    win.status.setText("就绪")
    win._download_builtin_selected()
    assert win.status.text() == "就绪"


def test_download_builtin_selected_without_libtorrent_warns(win, monkeypatch):
    monkeypatch.setattr(mw.downloader, "HAS_LIBTORRENT", False)
    warned = {}
    monkeypatch.setattr(
        mw.QMessageBox, "warning",
        lambda *a, **k: warned.setdefault("called", True))
    _add_row(win, "e" * 40)
    win._download_builtin_selected()
    assert warned.get("called") is True


# ---------- 下载管理对话框 ----------

def test_open_downloads_opens_dialog(win, monkeypatch):
    captured = {}

    class _FakeDialog:
        def __init__(self, worker, storage, parent):
            captured["args"] = (worker, storage, parent)

        def exec(self):
            captured["exec_called"] = True

    monkeypatch.setattr(mw, "DownloadDialog", _FakeDialog)
    monkeypatch.setattr(win, "_ensure_downloader", lambda: "FAKE_WORKER")
    win.open_downloads()
    assert captured["exec_called"] is True
    assert captured["args"][0] == "FAKE_WORKER"
    assert captured["args"][1] is win.storage


# ---------- 关闭窗口时停止下载线程 ----------

def test_close_stops_downloader_thread(win):
    stopped = {}

    class _FakeWorker:
        def join(self, timeout=None):
            stopped["joined"] = True

    win._downloader = _FakeWorker()
    win.close()
    assert stopped.get("joined") is True
    assert win._download_stop.is_set()


# ---------- 设置对话框下载 Tab ----------

def test_settings_dialog_has_download_tab_fields(qapp):
    from magent import config
    cfg = config.load()
    dlg = mw.SettingsDialog(cfg)
    assert hasattr(dlg, "download_dir_edit")
    assert hasattr(dlg, "download_conc")
    assert hasattr(dlg, "seed_after_done_cb")
    dlg.close()


class _V:
    """最小假控件：同时允许 .value()/.text()/.isChecked() 取回同一个值，
    避免为每种控件类型写三个假类。"""

    def __init__(self, v):
        self._v = v

    def value(self):
        return self._v

    def text(self):
        return self._v

    def isChecked(self):
        return self._v


def test_open_settings_persists_download_fields(win, monkeypatch, tmp_path):
    custom_dir = str(tmp_path / "my_dl")

    class _FakeDlg:
        def __init__(self, cfg, parent):
            self.port = _V(cfg["dht_port"])
            self.pps = _V(cfg["out_pps"])
            self.conc = _V(cfg["meta_concurrency"])
            self.timeout = _V(cfg["meta_timeout"])
            self.bep51_cb = _V(True)
            self.dark_cb = _V(cfg["dark_theme"])
            self.maid_greeting_cb = _V(False)
            self.ai_endpoint_edit = _V("")
            self.ai_model_edit = _V("")
            self.ai_key_edit = _V("")
            self.headless_cb = _V(False)
            self.health_start_cb = _V(True)
            self.proxy_edit = _V("")
            self.src_checks = []
            self.download_dir_edit = _V(custom_dir)
            self.download_conc = _V(5)
            self.seed_after_done_cb = _V(True)

        def exec(self):
            return mw.QDialog.Accepted

    monkeypatch.setattr(mw, "SettingsDialog", _FakeDlg)
    win.open_settings()
    assert win.cfg["download_dir"] == custom_dir
    assert win.cfg["download_max_concurrent"] == 5
    assert win.cfg["download_seed_after_done"] is True
