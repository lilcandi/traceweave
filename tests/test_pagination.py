"""「继续搜索」翻页能力与结果字段完整性的回归测试。

真实事故（2026-09-16）：
1. 只有 0cili 声明 supports_more，且它的"扩展轮"与首轮结果大量重复
   → 用户点「继续搜索」永远看到"没有更多结果了"。
2. UI 调 `search_more(q, timeout=...)` 时**没传 page**，而基类签名 page 无默认值
   → 一旦有源声明 supports_more 就会 TypeError；页码也无法递增。
3. bitsearch 曾是"只解析 hash+标题"，大小/做种/日期全丢（热度列恒为"?"）。

修法：Bitsearch 用它真实支持的 &page=N 深层分页（实测第 15 页仍有 20 条新结果），
UI 逐轮递增页码并把 page 传给 search_more。
"""
from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import patch

from magent.sources.bitsearch import BitsearchSource, parse_cards
from magent.sources import SOURCES

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = Path(__file__).resolve().parent / "bitsearch_sample.html"


def _source(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


# ---------- 适配器侧 ----------

def test_bitsearch_declares_pagination_contract():
    s = BitsearchSource()
    assert s.supports_more is True, "Bitsearch 未声明支持继续搜索"
    assert getattr(s, "more_rounds", 0) > 1, "轮次过少，用户点两下就没了"
    assert getattr(s, "initial_pages", 0) == 1, "首轮已消耗页数应为 1"


def test_search_uses_page_one_and_search_more_uses_next_page():
    """search() 不带 page；search_more(page=2) 必须真的请求 page=2。"""
    s = BitsearchSource()
    seen: list[str] = []

    def fake_get(url, timeout=12.0, headers=None):
        seen.append(url)
        return FIXTURE.read_text(encoding="utf-8")

    # 镜像并发竞速：每轮会同时请求全部镜像，按轮次分别校验
    with patch.object(s, "_http_get", side_effect=fake_get):
        s.search("wandering earth")
        first = list(seen)
        seen.clear()
        s.search_more("wandering earth", 2)
        second = list(seen)

    assert first and all("page=" not in u for u in first), f"首轮不该带 page: {first}"
    assert second and all("page=2" in u for u in second), f"继续搜索未请求第 2 页: {second}"


def test_search_more_does_not_go_backwards():
    """页码下限保护：误传 1/0 时不得回退抓首页（否则永远在原地打转）。"""
    s = BitsearchSource()
    seen: list[str] = []
    with patch.object(s, "_http_get",
                      side_effect=lambda url, timeout=12.0, headers=None:
                      (seen.append(url), FIXTURE.read_text(encoding="utf-8"))[1]):
        s.search_more("x", 1)
        s.search_more("x", 0)
    assert all("page=2" in u for u in seen), seen


def test_base_search_more_page_has_default():
    """基类 page 必须有默认值 —— UI 早期只传 timeout，缺省会 TypeError。"""
    import inspect
    from magent.sources.base import SearchSource
    sig = inspect.signature(SearchSource.search_more)
    assert sig.parameters["page"].default is not inspect.Parameter.empty


# ---------- 解析字段（热度/大小/日期） ----------

def test_parsed_cards_carry_size_seeders_and_date():
    """锁住字段不再丢失：热度列依赖 seeders，排序依赖 total_size/added。"""
    assert FIXTURE.exists(), "缺少 bitsearch 页面夹具"
    cards = parse_cards(FIXTURE.read_text(encoding="utf-8"))
    assert cards, "夹具解析不出结果"
    with_size = [c for c in cards if c["total_size"] > 0]
    with_seed = [c for c in cards if c["seeders"] is not None]
    with_date = [c for c in cards if c["added"]]
    assert len(with_size) >= len(cards) * 0.8, f"大小缺失过多: {len(with_size)}/{len(cards)}"
    assert len(with_seed) >= len(cards) * 0.8, f"做种数缺失过多: {len(with_seed)}/{len(cards)}"
    assert len(with_date) >= len(cards) * 0.8, f"日期缺失过多: {len(with_date)}/{len(cards)}"
    # infohash 必须是 40 位 hex
    assert all(len(c["infohash"]) == 40 for c in cards)


# ---------- UI 侧接线 ----------

def test_ui_passes_page_and_tracks_it():
    src = _source("magent/ui/main_window.py")
    assert "_more_page" in src, "UI 未记录下一页页码"
    tree = ast.parse(src)
    # search_more 调用必须带 page 实参
    calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "search_more"]
    assert calls, "UI 未调用 search_more"
    for c in calls:
        assert len(c.args) >= 2, "search_more 调用未传 page（页码无法递增）"


def test_ui_button_only_enabled_when_rounds_remain():
    """轮次用尽后按钮必须置灰，不能留个点了没反应的按钮。"""
    src = _source("magent/ui/main_window.py")
    assert "any(v > 0 for v in self._more_rounds.values())" in src, \
        "按钮可用性未按'还有剩余轮次'判断"


def test_sources_declaring_more_are_registered():
    """至少有一个内置源支持继续搜索（否则功能形同虚设）。"""
    capable = [s.id for s in SOURCES if getattr(s, "supports_more", False)
               and getattr(s, "more_rounds", 0) > 0]
    assert "bitsearch" in capable, f"支持翻页的源: {capable}"
