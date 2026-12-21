"""v3 P0 功能回归：布尔语法 / 可信度 / 合规范围 / 监控任务。"""
from magent import compliance, query, scoring
from magent.storage import Storage


def test_parse_query_and_or_not():
    pq = query.parse_query('星际穿越 AND 1080p -cam "director cut"')
    assert "星际穿越" in pq.include and "1080p" in pq.include
    assert "cam" in pq.exclude
    assert "director cut" in pq.include  # 短语内的空格不被拆开
    assert "NOT" in pq.fts5


def test_parse_query_or():
    pq = query.parse_query('猫 OR 狗')
    assert pq.any_terms == ["猫", "狗"]
    assert "OR" in pq.fts5


def test_parse_query_fields():
    pq = query.parse_query('ubuntu site:ubuntu.com type:video')
    assert pq.fields == {"site": "ubuntu.com", "type": "video"}
    assert pq.include == ["ubuntu"]


def test_parse_query_empty_safe():
    pq = query.parse_query('')
    assert pq.is_empty


def test_score_result_signals():
    now = 1_700_000_000
    base = {"infohash": "a" * 40, "source": "apibay", "seeders": 0,
            "added": now - 30 * 86400}
    low = scoring.score_result(base, now)
    high = scoring.score_result({**base, "_sources": ["apibay", "csv", "nyaa"],
                                 "seeders": 1000, "added": now - 3600}, now)
    assert high > low + 20
    assert scoring.score_label(high) in ("★★★★★", "★★★★☆")
    dead = scoring.score_result({**base, "source": "btsow"}, now)
    assert dead < low


def test_compliance_scope():
    assert compliance.check_scope("https://example.com/page")[0] is True
    assert compliance.check_scope("http://abc.onion/x")[0] is False
    assert compliance.check_scope("http://192.168.1.1/")[0] is False
    assert compliance.check_scope("http://127.0.0.1:8080/")[0] is False
    assert compliance.check_scope("tor://abcdef")[0] is False


def test_watchlist_roundtrip(tmp_path):
    st = Storage(tmp_path / "t.db")
    assert st.add_watch("三体 4K") is True
    assert st.add_watch("三体 4K") is False  # 幂等
    assert st.add_watch("") is False
    watches = st.get_watches()
    assert len(watches) == 1
    assert watches[0]["keyword"] == "三体 4K"
    st.mark_watch_notified("三体 4K", 3)
    assert st.get_watches()[0]["hits"] == 3
    st.remove_watch("三体 4K")
    assert st.get_watches() == []
