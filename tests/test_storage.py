import time

import pytest

from magent.storage import Storage


@pytest.fixture()
def st(tmp_path):
    return Storage(tmp_path / "test.db")


def _ih(n: int) -> str:
    return f"{n:040x}"


def test_upsert_dht_dedup(st):
    assert st.upsert_dht([_ih(1), _ih(2), _ih(1)]) == 2
    assert st.counts()["total"] == 2


def test_metadata_and_search(st):
    st.upsert_dht([_ih(1)])
    st.save_metadata(_ih(1), "Ubuntu 24.04 Desktop amd64.iso", 6 * 1024**3,
                     [("Ubuntu 24.04 Desktop amd64.iso", 6 * 1024**3)])
    rows, total = st.search("ubuntu")
    assert total == 1
    assert rows[0]["name"].startswith("Ubuntu")
    assert rows[0]["ext"] == "iso"
    assert rows[0]["metadata_at"] is not None


def test_cjk_substring_search(st):
    st.upsert_magnet(_ih(3), "星际穿越.Interstellar.2014.4K.mkv", None)
    st.save_metadata(_ih(3), "星际穿越.Interstellar.2014.4K.mkv", 1, [])
    rows, total = st.search("星际穿越")
    assert total == 1
    rows, total = st.search("穿越")
    assert total == 1


def test_short_token_mixed_query(st):
    """混合查询里的短词元（<3 字，trigram 匹配不到）不能再把整条查询拖成 0 结果。"""
    st.save_metadata(_ih(50), "三体.电视剧.2023.1080p.mkv", 1, [])
    rows, total = st.search("三体 电视剧")
    assert total == 1
    assert rows[0]["name"].startswith("三体")
    rows, total = st.search("电视剧 三体")  # 词元顺序无关
    assert total == 1
    rows, total = st.search("三体")  # 纯短词元查询走 LIKE 子串
    assert total == 1


def test_type_and_size_filters(st):
    st.save_metadata(_ih(10), "movie.mkv", 5 * 1024**3, [])
    st.save_metadata(_ih(11), "doc.pdf", 1024, [])
    rows, total = st.search("", types=["video"])
    assert total == 1 and rows[0]["ext"] == "mkv"
    rows, total = st.search("", min_size=2048)
    assert total == 1 and rows[0]["name"] == "movie.mkv"


def test_pending_queue_and_attempts(st):
    st.upsert_dht([_ih(20), _ih(21), _ih(22)])
    assert sorted(st.pending(10, 2, set())) == [_ih(20), _ih(21), _ih(22)]
    st.bump_attempts(_ih(20))
    st.bump_attempts(_ih(20))
    got = st.pending(10, 2, set())
    assert _ih(20) not in got  # 重试次数耗尽，不再出队
    assert st.pending(10, 2, {_ih(21), _ih(22)}) == []  # 在途集合被排除
    st.bump_attempts(_ih(21))
    assert st.pending(10, 2, {_ih(22)}) == [_ih(21)]  # attempts 小者先出队


def test_upsert_magnet_updates_dn(st):
    st.upsert_magnet(_ih(30), "我的文件", 123)
    assert st.upsert_magnet(_ih(30), None, None) is False  # 重复导入不新增
    rows, _ = st.search("我的文件")
    assert rows[0]["total_size"] == 123


def test_favorites_and_history(st):
    st.upsert_dht([_ih(40)])
    st.set_favorite(_ih(40), True)
    assert st.counts()["favorites"] == 1
    st.set_favorite(_ih(40), False)
    assert st.counts()["favorites"] == 0
    st.add_history("钢铁侠")
    st.add_history("钢铁侠")
    assert len(st.get_history()) == 1


def test_migration_on_legacy_db_without_seeders(tmp_path):
    """老库（无 seeders/added 列）打开时不得崩溃，且必须自动补列。

    真实事故：把 `CREATE INDEX ... ON torrent(seeders)` 写进了 _SCHEMA_BASE，
    而 executescript 在建索引时列还不存在（老库的 CREATE TABLE IF NOT EXISTS
    不会加列），导致**每次启动都抛 no such column: seeders，软件完全打不开**。
    修法：索引创建移到补列之后；本测试用真正缺列的老库复现。
    """
    import sqlite3
    db = tmp_path / "legacy.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE torrent(
            id INTEGER PRIMARY KEY, infohash TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL DEFAULT '', total_size INTEGER NOT NULL DEFAULT 0,
            file_count INTEGER NOT NULL DEFAULT 0, ext TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'dht', attempts INTEGER NOT NULL DEFAULT 0,
            discovered_at INTEGER NOT NULL, metadata_at INTEGER);
        INSERT INTO torrent(infohash, name, discovered_at) VALUES('abc', '旧数据', 1);
    """)
    con.commit()
    con.close()

    st = Storage(db)  # 不得抛异常

    con = sqlite3.connect(db)
    cols = {r[1] for r in con.execute("PRAGMA table_info(torrent)")}
    assert "seeders" in cols and "added" in cols, "老库未被补列"
    assert con.execute("SELECT COUNT(*) FROM torrent").fetchone()[0] == 1, "老数据丢失"
    idx = {r[1] for r in con.execute("PRAGMA index_list(torrent)")}
    assert "idx_torrent_seeders" in idx, "seeders 索引未建立"
    con.close()

    # 补列后热度字段可正常写入与排序
    st.upsert_web([{"infohash": "b" * 40, "name": "新资源.mkv",
                    "total_size": 1024, "seeders": 88, "source": "bitsearch"}])
    rows, _ = st.search("", order="seeders", limit=5)
    assert rows[0]["seeders"] == 88 and rows[0]["name"] == "新资源.mkv"
