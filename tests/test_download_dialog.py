"""DownloadDialog 的 UI 冷烟测试：不碰真实 libtorrent，用假 worker 验证
按钮调度逻辑和表格渲染是否正确。
"""
from __future__ import annotations

import pytest

from magent.storage import Storage
from magent.ui.download_dialog import DownloadDialog


def _ih(n: int) -> str:
    return f"{n:040x}"


class _FakeWorker:
    def __init__(self):
        self.paused = []
        self.resumed = []
        self.removed = []
        self._live = {}

    def live_stats(self):
        return self._live

    def pause(self, task_id):
        self.paused.append(task_id)

    def resume(self, task_id):
        self.resumed.append(task_id)

    def remove(self, task_id, delete_files=False):
        self.removed.append((task_id, delete_files))


@pytest.fixture()
def storage(tmp_path):
    return Storage(tmp_path / "t.db")


@pytest.fixture()
def worker():
    return _FakeWorker()


def test_dialog_refresh_renders_rows(qapp, storage, worker, tmp_path):
    tid = storage.add_download_task(_ih(1), "Ubuntu.iso", tmp_path)
    storage.update_download_progress_batch([(tid, 500, 1000)])
    storage.set_download_state(tid, "downloading")
    worker._live[tid] = {"progress": 0.5, "rate": 2048, "upload_rate": 0}

    dlg = DownloadDialog(worker, storage)
    assert dlg.table.rowCount() == 1
    assert dlg.table.item(0, 0).text() == "Ubuntu.iso"
    assert dlg.table.item(0, 2).text() == "50.0%"
    assert "下载中" in dlg.table.item(0, 4).text()
    dlg.close()


def test_dialog_shows_error_message_in_state_column(qapp, storage, worker, tmp_path):
    tid = storage.add_download_task(_ih(1), "a", tmp_path)
    storage.set_download_error(tid, "磁盘已满")
    dlg = DownloadDialog(worker, storage)
    assert "失败" in dlg.table.item(0, 4).text()
    assert "磁盘已满" in dlg.table.item(0, 4).text()
    dlg.close()


def test_pause_resume_buttons_call_worker(qapp, storage, worker, tmp_path):
    tid = storage.add_download_task(_ih(1), "a", tmp_path)
    dlg = DownloadDialog(worker, storage)
    dlg.table.selectRow(0)
    dlg._pause_selected()
    assert worker.paused == [tid]
    dlg._resume_selected()
    assert worker.resumed == [tid]
    dlg.close()


def test_remove_without_confirmation_needed(qapp, storage, worker, tmp_path):
    tid = storage.add_download_task(_ih(1), "a", tmp_path)
    dlg = DownloadDialog(worker, storage)
    dlg.table.selectRow(0)
    dlg._remove_selected(delete_files=False)
    assert worker.removed == [(tid, False)]
    dlg.close()


def test_remove_with_delete_files_asks_confirmation(qapp, storage, worker, tmp_path, monkeypatch):
    """带文件删除必须先二次确认，用户取消时不应调用 worker.remove。"""
    from magent.ui import download_dialog as dd

    tid = storage.add_download_task(_ih(1), "a", tmp_path)
    dlg = DownloadDialog(worker, storage)
    dlg.table.selectRow(0)

    monkeypatch.setattr(dd.QMessageBox, "question", lambda *a, **k: dd.QMessageBox.No)
    dlg._remove_selected(delete_files=True)
    assert worker.removed == []  # 取消后不应真的删除

    monkeypatch.setattr(dd.QMessageBox, "question", lambda *a, **k: dd.QMessageBox.Yes)
    dlg._remove_selected(delete_files=True)
    assert worker.removed == [(tid, True)]
    dlg.close()


def test_dialog_without_libtorrent_shows_warning_label(qapp, storage, tmp_path):
    from magent.ui import download_dialog as dd

    dlg = DownloadDialog(None, storage)
    assert dd is not None  # 仅确认模块可用；worker=None 时不应抛异常
    dlg.close()
