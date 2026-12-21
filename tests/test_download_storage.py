"""download_task 表的 Storage CRUD（v2.0 内置下载器的任务队列），风格对齐 test_storage.py。"""
import pytest

from magent.storage import Storage


@pytest.fixture()
def st(tmp_path):
    return Storage(tmp_path / "test.db")


def _ih(n: int) -> str:
    return f"{n:040x}"


def test_add_and_get_download_task(st, tmp_path):
    tid = st.add_download_task(_ih(1), "Ubuntu.iso", tmp_path / "dl",
                               seed_after_done=False)
    row = st.get_download_task(tid)
    assert row["infohash"] == _ih(1)
    assert row["name"] == "Ubuntu.iso"
    assert row["state"] == "queued"
    assert row["seed_after_done"] == 0
    assert row["downloaded"] == 0
    assert row["total_size"] == 0
    assert row["completed_at"] is None


def test_get_download_task_missing_returns_none(st):
    assert st.get_download_task(9999) is None


def test_list_download_tasks_order(st, tmp_path):
    t1 = st.add_download_task(_ih(1), "a", tmp_path)
    t2 = st.add_download_task(_ih(2), "b", tmp_path)
    rows = st.list_download_tasks()
    assert [r["id"] for r in rows] == [t1, t2]


def test_set_download_state_completed_sets_completed_at(st, tmp_path):
    tid = st.add_download_task(_ih(1), "a", tmp_path)
    st.set_download_state(tid, "completed")
    row = st.get_download_task(tid)
    assert row["state"] == "completed"
    assert row["completed_at"] is not None


def test_set_download_state_non_completed_leaves_completed_at_null(st, tmp_path):
    tid = st.add_download_task(_ih(1), "a", tmp_path)
    st.set_download_state(tid, "paused")
    row = st.get_download_task(tid)
    assert row["state"] == "paused"
    assert row["completed_at"] is None


def test_set_download_error(st, tmp_path):
    tid = st.add_download_task(_ih(1), "a", tmp_path)
    st.set_download_error(tid, "磁盘已满")
    row = st.get_download_task(tid)
    assert row["state"] == "error"
    assert "磁盘已满" in row["error_msg"]


def test_set_download_error_truncates_long_message(st, tmp_path):
    tid = st.add_download_task(_ih(1), "a", tmp_path)
    st.set_download_error(tid, "x" * 1000)
    row = st.get_download_task(tid)
    assert len(row["error_msg"]) == 500


def test_update_download_progress_batch(st, tmp_path):
    t1 = st.add_download_task(_ih(1), "a", tmp_path)
    t2 = st.add_download_task(_ih(2), "b", tmp_path)
    st.update_download_progress_batch([(t1, 100, 1000), (t2, 50, 500)])
    rows = {r["id"]: r for r in st.list_download_tasks()}
    assert rows[t1]["downloaded"] == 100 and rows[t1]["total_size"] == 1000
    assert rows[t2]["downloaded"] == 50 and rows[t2]["total_size"] == 500


def test_update_download_progress_batch_empty_is_noop(st):
    st.update_download_progress_batch([])  # 不应报异常


def test_delete_download_task(st, tmp_path):
    tid = st.add_download_task(_ih(1), "a", tmp_path)
    st.delete_download_task(tid)
    assert st.get_download_task(tid) is None
    assert st.list_download_tasks() == []
