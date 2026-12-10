"""黑马磁力（heimabo）适配器的离线测试（全部打桩，不碰真实网络）。

fixture 照抄 2026-10 实测页面结构：
- 列表块 <ul class="list-unstyled">，首块是外链广告（title href 非 /detail/）；
- 详情页含 种子哈希：40位HEX；
- 未通关会话访问 /search 返回 4.4KB 壳页面，通关协议 gen→verify 后放行。
"""
import json
from unittest.mock import patch

from magent.sources.heimabo import HeimaSource, parse_date, parse_detail_hash, parse_rows

# 列表页片段：1 个广告块 + 2 个真实条目（第 2 个与第 1 个同 path 用于去重测试）
SEARCH_HTML = """<html><body>
<ul class="list-unstyled" style="margin-top: 15px;">
 <li><a class="result-resource-title common-link" href="https://v.lihuatvs.cc/video/d35d?ref=23683" target="_blank"><span class="label label-primary">在线</span>广告条目</a></li>
 <li class="result-resource-meta-info">
  <a class="common-link" title="Download using magnet" target="_blank" href="https://v.lihuatvs.cc/video/d35d?ref=23683"><i class="fa fa-magnet"></i> 磁力链接</a>
  文件大小:&nbsp;<span class="result-resource-meta-info-value">2.63 GB</span>
  文件数量:&nbsp;<span class="result-resource-meta-info-value">0</span>
  收录时间:&nbsp;<span class="result-resource-meta-info-value">2025-04-04T15:30:06</span></li>
</ul>
<ul class="list-unstyled" style="margin-top: 15px;">
 <li><a class="result-resource-title common-link" href="/detail/0B80E/CQEGU6b0uvGziIiP4asT2HlGFxG" target="_blank">海賊<span class="highlight">王</span></a></li>
 <li class="result-resource-meta-info">
  <a class="common-link" title="Download using magnet" target="_blank" href="/detail/0B80E/CQEGU6b0uvGziIiP4asT2HlGFxG"><i class="fa fa-magnet"></i> 磁力链接</a>
  文件大小:&nbsp;<span class="result-resource-meta-info-value">41.87 GB</span>
  文件数量:&nbsp;<span class="result-resource-meta-info-value">492</span>
  收录时间:&nbsp;<span class="result-resource-meta-info-value">2019-02-14 23:07:02</span></li>
 <li class="result-resource-file"><span><i class="fa fa-file-video-o"></i>&nbsp海贼王-215~216集.rmvb</span><span class="result-resource-file-size">157.86 MB</span></li>
</ul>
<ul class="list-unstyled" style="margin-top: 15px;">
 <li><a class="result-resource-title common-link" href="/detail/6C69B/sNJc9IO3FZNnPxbAZKZ3BXBxmdO" target="_blank">海贼王剧场版</a></li>
 <li class="result-resource-meta-info">
  <a class="common-link" title="Download using magnet" target="_blank" href="/detail/6C69B/sNJc9IO3FZNnPxbAZKZ3BXBxmdO"><i class="fa fa-magnet"></i> 磁力链接</a>
  文件大小:&nbsp;<span class="result-resource-meta-info-value">700 MiB</span>
  收录时间:&nbsp;<span class="result-resource-meta-info-value">2024-11-07 16:33:04</span></li>
</ul>
</body></html>"""

# 未通关的壳页面（与首页共用，4.4KB 量级）
SHELL_HTML = '<!DOCTYPE html><html><title>黑马磁力 - 专业的种子搜索、磁力链接搜索引擎</title><body>form only</body></html>'

# 详情页片段：资源详情面板带 种子哈希
DETAIL_HTML = """<html><body>
<h3>海賊王</h3>
<div class="panel-body"><ul class="list-unstyled">
 <li>文件数目：1042</li><li>文件大小：381.67 GB</li>
 <li>收录时间：2023-04-22 16:19:22</li>
 <li>种子哈希：57DF0EC200FCECA5464E2350BAD70D5F0E1E1D14</li>
</ul></div>
<div id="detail-magnet-panel" class="panel-body">
 <a id="magnet" href="magnet:?xt=urn:btih:57DF0EC200FCECA5464E2350BAD70D5F0E1E1D14">magnet</a></div>
</body></html>"""

DETAIL_HTML_2 = DETAIL_HTML.replace(
    "57DF0EC200FCECA5464E2350BAD70D5F0E1E1D14", "1A2B3C4D5E6F708192A3B4C5D6E7F8091A2B3C4D")

GEN_JSON = json.dumps({"errno": 0, "token": "tok_123"})


def test_parse_rows_filters_ads_and_extracts():
    rows = parse_rows(SEARCH_HTML)
    assert len(rows) == 2, f"广告块必须被过滤，实际 {len(rows)}"
    r0 = rows[0]
    assert r0["path"] == "/detail/0B80E/CQEGU6b0uvGziIiP4asT2HlGFxG"
    assert r0["title"] == "海賊王"          # 标签剥净，高亮 span 不留
    assert r0["size"] == int(41.87 * 1024**3)
    assert r0["added"] == parse_date("2019-02-14 23:07:02")
    assert rows[1]["size"] == 700 * 1024**2  # MiB 单位
    assert rows[1]["added"] is not None


def test_parse_date_handles_both_formats():
    """收录时间有空格和 ISO 两种形态，都要能解析。"""
    assert parse_date("2019-02-14 23:07:02") is not None
    assert parse_date("2025-04-04T15:30:06") is not None
    assert parse_date("garbage") is None


def test_parse_detail_hash():
    assert parse_detail_hash(DETAIL_HTML) == "57df0ec200fceca5464e2350bad70d5f0e1e1d14"  # 小写归一化
    assert parse_detail_hash(SHELL_HTML) is None


def _router(solved_flag, search_html=SEARCH_HTML):
    """伪造 _get：按 URL 路由挑战协议与页面。"""
    calls = []

    def fake_get(url, timeout, referer=None):
        calls.append(url)
        if "/anti/recaptcha/v4/gen" in url:
            return GEN_JSON
        if "/anti/recaptcha/v4/verify" in url:
            solved_flag["ok"] = True
            return ""
        if "/detail/6C69B/" in url:
            return DETAIL_HTML_2
        if "/detail/" in url:
            return DETAIL_HTML
        if "/search?" in url:
            return search_html if solved_flag.get("ok") else SHELL_HTML
        return SHELL_HTML  # 首页

    return fake_get, calls


def test_search_solves_challenge_then_two_stage():
    """未通关 → 壳页面 → 自动解挑战 → 两段式抓详情 → 结果含真实哈希。"""
    s = HeimaSource()
    solved = {"ok": False}
    fake_get, calls = _router(solved)
    with patch.object(s, "_get", side_effect=fake_get):
        out = s.search("海贼王")
    assert len(out) == 2, out
    r0 = out[0]
    assert r0["infohash"] == "57df0ec200fceca5464e2350bad70d5f0e1e1d14"
    assert r0["source"] == "heimabo"
    assert r0["name"] == "海賊王"
    assert r0["total_size"] == int(41.87 * 1024**3)
    assert "/detail/" in r0["detail"]      # 详情链接带回，浏览器打开用
    # 通关协议确实走了一遍：gen + verify
    assert any("/anti/recaptcha/v4/gen" in c for c in calls)
    assert any("/anti/recaptcha/v4/verify" in c for c in calls)


def test_search_more_uses_page_param():
    """继续搜索翻页：p=N 参数要带上，详情照常两段式。"""
    s = HeimaSource()
    solved = {"ok": True}  # 会话已通关
    fake_get, calls = _router(solved)
    with patch.object(s, "_get", side_effect=fake_get):
        out = s.search_more("海贼王", page=2)
    assert len(out) == 2
    assert any("p=2" in c for c in calls)


def test_solve_failure_returns_empty():
    """挑战解不开（如 gen 一直失败）必须返回 []，不能抛异常拖垮聚合搜索。"""
    s = HeimaSource()

    def failing_get(url, timeout, referer=None):
        if "/anti/recaptcha/v4/gen" in url:
            return json.dumps({"errno": 5})  # 服务端拒绝
        if "/search?" in url:
            return SHELL_HTML  # 永远壳
        return SHELL_HTML

    with patch.object(s, "_get", side_effect=failing_get):
        assert s.search("x") == []


def test_detail_bounce_is_retried():
    """详情页偶发被弹回壳页面：重试一次而不是直接丢条目。"""
    s = HeimaSource()
    detail_calls = {"n": 0}

    def fake_get(url, timeout, referer=None):
        if "/detail/6C69B/" in url:
            return DETAIL_HTML_2
        if "/detail/" in url:
            detail_calls["n"] += 1
            # 第一次访问被弹回壳，之后恢复正常（模拟站方瞬时限流）
            return DETAIL_HTML if detail_calls["n"] >= 2 else SHELL_HTML
        if "/search?" in url:
            return SEARCH_HTML
        return SHELL_HTML

    with patch.object(s, "_get", side_effect=fake_get):
        out = s.search("海贼王")
    assert len(out) == 2, f"重试后两条都应拿到，实际 {len(out)}"
    assert detail_calls["n"] == 2  # 第1条失败+重试成功；第2条(6C69B)走另一路由未计数


def test_network_error_returns_empty():
    """网络异常必须按契约转空列表。"""
    s = HeimaSource()
    with patch.object(s, "_get", side_effect=OSError("boom")):
        assert s.search("海贼王") == []
        assert s.search_more("海贼王", page=2) == []
    assert s.search("  ") == []
