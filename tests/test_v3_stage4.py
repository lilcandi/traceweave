"""v3 阶段4 P1 回归：网页正文抓取 / 离线存储 / 规则包 / 时间线。"""
import json

from magent import articles
from magent.rules import RuleSource, load_rules
from magent.storage import Storage


def test_article_parser_extracts_text():
    p = articles._ArticleParser()
    p.feed("<html><head><title>标题 X</title><style>noise</style></head>"
           "<body><nav>导航</nav><p>正文第一段。</p><p>正文第二段。</p>"
           "<script>evil()</script></body></html>")
    title, text = p.result()
    assert title == "标题 X"
    assert "正文第一段" in text and "正文第二段" in text
    assert "noise" not in text and "导航" not in text and "evil" not in text


def test_article_storage_roundtrip(tmp_path):
    st = Storage(tmp_path / "t.db")
    art = {"url": "https://e.com/a", "title": "T", "text": "hello world body",
           "content_hash": "h", "fetched_at": 1700000000}
    st.save_article(art)
    got = st.get_article("https://e.com/a")
    assert got["title"] == "T" and "hello" in got["text"]
    assert len(st.search_articles("hello")) == 1
    assert len(st.search_articles("nope")) == 0
    # 重复保存走 upsert 不报错
    st.save_article({**art, "title": "T2"})
    assert st.get_article("https://e.com/a")["title"] == "T2"


def test_rule_source_html_parsing():
    html = ('<a href="magnet:?xt=urn:btih:' + "A" * 40 + '">Movie 1080p 1.2GB</a>'
            '<a href="magnet:?xt=urn:btih:' + "B" * 40 + '">Show 720p</a>')
    rule = {"id": "r", "name": "R", "type": "html", "url": "https://x/?q={q}",
            "item": r'<a[^>]*href="(magnet:[^"]+)"[^>]*>(.*?)</a>',
            "infohash_group": 1, "title_group": 2,
            "size_re": r"(\d+(?:\.\d+)?\s*[KMGT]i?B)"}
    src = RuleSource(rule)

    class _S(RuleSource):
        def _http_get(self, url, timeout=12.0, headers=None, proxy=None):
            return html
    s = _S(rule)
    rows = s.search("x")
    assert len(rows) == 2
    assert rows[0]["infohash"] == "a" * 40
    assert rows[0]["total_size"] > 0


def test_rule_source_json_parsing():
    payload = json.dumps({"data": [
        {"hash": "C" * 40, "name": "Json Item", "size": "2 GB"},
        {"hash": "bad", "name": "skip"},
    ]})
    rule = {"id": "j", "type": "json", "url": "https://x/?q={q}", "list_key": "data",
            "infohash_field": "hash", "title_field": "name", "size_field": "size"}

    class _S(RuleSource):
        def _http_get(self, url, timeout=12.0, headers=None, proxy=None):
            return payload
    rows = _S(rule).search("x")
    assert len(rows) == 1
    assert rows[0]["infohash"] == "c" * 40
    assert rows[0]["name"] == "Json Item"


def test_load_rules_skips_invalid(tmp_path):
    (tmp_path / "good.json").write_text(json.dumps(
        {"id": "g", "url": "https://x/?q={q}", "item": "(magnet:[^\"']+)"}), encoding="utf-8")
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "nourl.json").write_text(json.dumps({"id": "n"}), encoding="utf-8")
    rules = load_rules(tmp_path)
    assert [r.id for r in rules] == ["g"]
