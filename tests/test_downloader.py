"""magent/downloader.py 的逻辑测试：用假的 libtorrent 模块（不碰真实网络/磁盘下载），
只验证 DownloadWorker 对外 API 与 alert 处理的记账逻辑是否正确。
"""
from __future__ import annotations

import threading
import types

import pytest

from magent import downloader
from magent.storage import Storage


def _ih(n: int) -> str:
    return f"{n:040x}"


class _FakeTorrentFlags:
    paused = 1


class _FakeOptionsT:
    delete_files = 1


class _FakeAtp:
    def __init__(self):
        self.save_path = ""
        self.flags = 0


class _FakeHandle:
    """用自增 id 区分不同种子；需要可哈希（放进 dict 的 key）。"""
    _next_id = 0

    def __init__(self):
        _FakeHandle._next_id += 1
        self.id = _FakeHandle._next_id
        self.paused_called = False
        self.resumed_called = False

    def pause(self):
        self.paused_called = True

    def resume(self):
        self.resumed_called = True

    def __hash__(self):
        return self.id

    def __eq__(self, other):
        return isinstance(other, _FakeHandle) and other.id == self.id


class _FakeSession:
    def __init__(self):
        self.added = []
        self.removed = []
        self.last_settings = None

    def add_torrent(self, atp):
        h = _FakeHandle()
        self.added.append((atp, h))
        return h

    def remove_torrent(self, handle, *flags):
        self.removed.append((handle, flags))

    def post_torrent_updates(self):
        pass

    def pop_alerts(self):
        return []

    def pause(self):
        pass

    def get_settings(self):
        return {}

    def apply_settings(self, s):
        self.last_settings = s


class _FakeStateUpdateAlert:
    def __init__(self, status_list):
        self.status = status_list


class _FakeStatus:
    def __init__(self, handle, progress, total_wanted, total_wanted_done,
                download_rate=0, upload_rate=0):
        self.handle = handle
        self.progress = progress
        self.total_wanted = total_wanted
        self.total_wanted_done = total_wanted_done
        self.download_rate = download_rate
        self.upload_rate = upload_rate


class _FakeFinishedAlert:
    def __init__(self, handle):
        self.handle = handle


class _FakeErrorAlert:
    def __init__(self, handle, msg="磁盘已满"):
        self.handle = handle
        self._msg = msg

    def message(self):
        return self._msg


def _make_fake_lt():
    return types.SimpleNamespace(
        parse_magnet_uri=lambda uri: _FakeAtp(),
        torrent_flags=_FakeTorrentFlags(),
        options_t=_FakeOptionsT(),
        state_update_alert=_FakeStateUpdateAlert,
        torrent_finished_alert=_FakeFinishedAlert,
        torrent_error_alert=_FakeErrorAlert,
        session=_FakeSession,
        alert=types.SimpleNamespace(
            category_t=types.SimpleNamespace(
                status_notification=1, error_notification=2,
                storage_notification=4)),
    )


@pytest.fixture()
def worker(tmp_path, monkeypatch):
    monkeypatch.setattr(downloader, "lt", _make_fake_lt())
    monkeypatch.setattr(downloader, "HAS_LIBTORRENT", True)
    storage = Storage(tmp_path / "t.db")
    w = downloader.DownloadWorker(storage, {}, threading.Event())
    w._ses = _FakeSession()
    w._ready.set()
    return w


# ---------- add_task / 去重 ----------

def test_add_task_creates_handle_and_db_row(worker, tmp_path):
    tid = worker.add_task(_ih(1), "Ubuntu.iso", tmp_path)
    assert tid in worker._handles
    row = worker.storage.get_download_task(tid)
    assert row["state"] == downloader.STATE_DOWNLOADING
    atp, _handle = worker._ses.added[0]
    assert atp.flags == 0   # 关键区别于 metadata.py：不设 upload_mode


def test_add_task_dedup_same_infohash(worker, tmp_path):
    tid1 = worker.add_task(_ih(1), "a", tmp_path)
    tid2 = worker.add_task(_ih(1), "a", tmp_path)
    assert tid1 == tid2
    assert len(worker._ses.added) == 1


def test_add_task_without_libtorrent_marks_error(tmp_path, monkeypatch):
    monkeypatch.setattr(downloader, "HAS_LIBTORRENT", False)
    storage = Storage(tmp_path / "t2.db")
    w = downloader.DownloadWorker(storage, {}, threading.Event())
    tid = w.add_task(_ih(9), "a", tmp_path)
    row = storage.get_download_task(tid)
    assert row["state"] == downloader.STATE_ERROR
    assert "libtorrent" in row["error_msg"]


# ---------- 暂停/继续/删除 ----------

def test_pause_resume(worker, tmp_path):
    tid = worker.add_task(_ih(1), "a", tmp_path)
    handle = worker._handles[tid]
    worker.pause(tid)
    assert handle.paused_called
    assert worker.storage.get_download_task(tid)["state"] == downloader.STATE_PAUSED
    worker.resume(tid)
    assert handle.resumed_called
    assert worker.storage.get_download_task(tid)["state"] == downloader.STATE_DOWNLOADING


def test_remove_without_delete_files(worker, tmp_path):
    tid = worker.add_task(_ih(1), "a", tmp_path)
    handle = worker._handles[tid]
    worker.remove(tid, delete_files=False)
    assert tid not in worker._handles
    assert worker.storage.get_download_task(tid) is None
    assert worker._ses.removed == [(handle, ())]


def test_remove_with_delete_files(worker, tmp_path):
    tid = worker.add_task(_ih(1), "a", tmp_path)
    handle = worker._handles[tid]
    worker.remove(tid, delete_files=True)
    removed_handle, flags = worker._ses.removed[0]
    assert removed_handle is handle
    assert flags == (downloader.lt.options_t.delete_files,)


# ---------- alert 处理 ----------

def test_state_update_alert_updates_live_and_db(worker, tmp_path):
    tid = worker.add_task(_ih(1), "a", tmp_path)
    handle = worker._handles[tid]
    alert = _FakeStateUpdateAlert([
        _FakeStatus(handle, progress=0.5, total_wanted=1000, total_wanted_done=500,
                   download_rate=12345, upload_rate=0),
    ])
    worker._handle_alert(alert)
    live = worker.live_stats()
    assert live[tid]["progress"] == 0.5
    assert live[tid]["rate"] == 12345
    row = worker.storage.get_download_task(tid)
    assert row["downloaded"] == 500 and row["total_size"] == 1000


def test_finished_alert_marks_completed_and_pauses_when_not_seeding(worker, tmp_path):
    tid = worker.add_task(_ih(1), "a", tmp_path)
    handle = worker._handles[tid]
    worker._handle_alert(_FakeFinishedAlert(handle))
    assert worker.storage.get_download_task(tid)["state"] == downloader.STATE_COMPLETED
    assert handle.paused_called  # seed_after_done 默认 False，完成后应暂停


def test_finished_alert_keeps_seeding_when_configured(worker, tmp_path):
    tid = worker.add_task(_ih(1), "a", tmp_path, seed_after_done=True)
    handle = worker._handles[tid]
    worker._handle_alert(_FakeFinishedAlert(handle))
    assert worker.storage.get_download_task(tid)["state"] == downloader.STATE_COMPLETED
    assert not handle.paused_called


def test_error_alert_sets_error_state(worker, tmp_path):
    tid = worker.add_task(_ih(1), "a", tmp_path)
    handle = worker._handles[tid]
    worker._handle_alert(_FakeErrorAlert(handle, "磁盘已满"))
    row = worker.storage.get_download_task(tid)
    assert row["state"] == downloader.STATE_ERROR
    assert "磁盘已满" in row["error_msg"]


# ---------- 设置热更新 / 其他 ----------

def test_apply_settings_updates_active_downloads(worker):
    worker.apply_settings({"download_max_concurrent": 7})
    assert worker._ses.last_settings["active_downloads"] == 7
    assert worker._ses.last_settings["active_limit"] == 17


def test_live_stats_empty_initially(worker):
    assert worker.live_stats() == {}


def test_resolve_download_dir_defaults(tmp_path, monkeypatch):
    from magent import config
    fake_default = tmp_path / "downloads"
    monkeypatch.setattr(config, "DOWNLOAD_DIR", fake_default)
    d = downloader.resolve_download_dir({"download_dir": ""})
    assert d == fake_default
    assert fake_default.exists()


def test_resolve_download_dir_user_override(tmp_path):
    custom = tmp_path / "my_downloads"
    d = downloader.resolve_download_dir({"download_dir": str(custom)})
    assert d == custom
    assert custom.exists()
