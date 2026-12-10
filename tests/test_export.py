"""导出 CSV 列序 + 多选复制的回归测试。

真实 bug（2026-12 接手审查时发现）：
`export_results()` 的表头写的是 `COLS + ["magnet"]`（7 列），
数据行却写 8 个值 → 从「热度」开始整体错位一列，
导出的 CSV 里「来源」列装着扩张名、「infohash」列装着时间戳。
"""
from __future__ import annotations

import csv

import pytest
from PySide6.QtWidgets import QFileDialog

from magent.ui.main_window import EXPORT_COLS, MainWindow

ROW_A = {
    "infohash": "a" * 40,
    "name": "The.Wandering.Earth.II.2023.1080p.mkv",
    "total_size": 2550215369,
    "seeders": 50,
    "source": "apibay",
    "ext": "mkv",
    "discovered_at": 1700000000,
}
ROW_B = {
    "infohash": "b" * 40,
    "name": "另一种子",
    "total_size": 0,
    "seeders": None,
    "source": "web",
    "discovered_at": 1700000100,
}


@pytest.fixture
def window(qapp):
    w = MainWindow()
    w._merged = [dict(ROW_A), dict(ROW_B)]
    w._render_merged()
    yield w
    w.close()


def test_export_csv_header_and_rows_align(window, tmp_path, monkeypatch):
    out = tmp_path / "results.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(out), "CSV (*.csv)")))
    window.export_results()

    with out.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))

    header, first, second = rows[0], rows[1], rows[2]
    assert header == EXPORT_COLS
    assert len(first) == len(header), "数据列数与表头不一致（列会整体错位）"
    assert len(second) == len(header)

    # 表格可能带着列头排序，导出顺序以视图为准；这里按 infohash 取行核对
    recs = {dict(zip(header, row))["infohash"]: dict(zip(header, row))
            for row in (first, second)}
    rec = recs["a" * 40]
    assert rec["名称"] == ROW_A["name"]
    assert rec["大小(字节)"] == "2550215369"
    assert rec["类型"] == "mkv"
    assert rec["来源"] == "apibay"
    assert rec["做种数"] == "50"
    assert rec["磁力链接"].startswith("magnet:?xt=urn:btih:" + "a" * 40)

    # 缺失字段必须留空而不是错位；0 字节保留 0
    rec2 = recs["b" * 40]
    assert rec2["做种数"] == ""
    assert rec2["大小(字节)"] == "0"
    assert rec2["来源"] == "web"


def test_export_json_keeps_all_rows(window, tmp_path, monkeypatch):
    import json

    out = tmp_path / "results.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(out), "JSON (*.json)")))
    window.export_results()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert {d["infohash"] for d in data} == {"a" * 40, "b" * 40}


def test_multi_select_copies_every_link(window):
    """多选后复制：每一行都要有链接（旧实现只复制第一行）。"""
    window.table.selectAll()
    links = window._selected_links()
    assert len(links) == 2, links
    assert all(link.startswith("magnet:?xt=urn:btih:") for link in links)
    # 表格顺序由排序决定，按 hash 核对即可
    hashes = {link.split("&dn=")[0].rsplit(":", 1)[-1] for link in links}
    assert hashes == {"a" * 40, "b" * 40}
