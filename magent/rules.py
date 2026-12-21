"""自定义源规则包（v3.0 阶段4 P1）：纯 JSON 配置驱动的站点适配器。

借鉴 BTSOU 的 ResourceLibrary.ryx 思路，但**只接受声明式配置，绝不执行远程代码**。
一个规则长这样（data/rules/*.json 或用户导入）：
{
  "id": "mytpb", "name": "我的站点", "type": "html",
  "url": "https://site.example/search?q={q}",
  "need_proxy": false,
  "item": "<a[^>]*href=\"(magnet:[^\"]+)\"[^>]*>(.*?)</a>",
  "infohash_group": 1, "title_group": 2,
  "size_re": "(\\d+(?:\\.\\d+)?\\s*[KMGT]i?B)"
}

type 支持：
- "html"：用 item 正则逐条匹配，从指定捕获组取 infohash/标题，size 用可选正则
- "json"：item 是字段名，从 JSON 数组里取每条对象（如 {"type":"json","list_key":"data",
  "infohash_field":"hash","title_field":"name","size_field":"size"}）
"""
from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path

from .sources.base import SearchResult, SearchSource, extract_infohash, parse_size

_MAX_ITEMS = 100


class RuleSource(SearchSource):
    """由一条 JSON 规则实例化的源。"""

    def __init__(self, rule: dict):
        self.rule = rule
        self.id = str(rule.get("id") or "")
        self.name = str(rule.get("name") or self.id)
        self.enabled_by_default = bool(rule.get("enabled_by_default", False))
        self.need_proxy = bool(rule.get("need_proxy", False))
        self.site_url = str(rule.get("site_url") or "")
        self.probe_url = str(rule.get("probe_url") or "")
        self.probe_marker = str(rule.get("probe_marker") or "")
        self._url = str(rule.get("url") or "")
        self._item = re.compile(str(rule.get("item") or ""), re.S) if rule.get("item") else None
        self._size = re.compile(str(rule.get("size_re"))) if rule.get("size_re") else None

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q or not self._url:
            return []
        url = self._url.replace("{q}", urllib.parse.quote(q, safe=""))
        try:
            raw = self._http_get(url, timeout)
        except Exception:
            return []
        if self.rule.get("type") == "json":
            return self._parse_json(raw)
        return self._parse_html(raw)

    def _parse_html(self, raw: str) -> list:
        if self._item is None:
            return []
        ih_grp = int(self.rule.get("infohash_group", 1))
        title_grp = int(self.rule.get("title_group", 2))
        out: dict[str, SearchResult] = {}
        for m in self._item.finditer(raw or ""):
            try:
                ih = extract_infohash(m.group(ih_grp)) or ""
                title = re.sub(r"<[^>]+>", "", m.group(title_grp)).strip()
            except IndexError:
                continue
            if len(ih) != 40:
                continue
            size = parse_size(self._size.search(m.group(0)).group(1)) \
                if self._size and self._size.search(m.group(0)) else 0
            out.setdefault(ih, SearchResult(ih, title, size, None, None, source=self.id))
            if len(out) >= _MAX_ITEMS:
                break
        return list(out.values())

    def _parse_json(self, raw: str) -> list:
        try:
            data = json.loads(raw)
        except ValueError:
            return []
        list_key = self.rule.get("list_key")
        rows = data.get(list_key) if list_key and isinstance(data, dict) else data
        if not isinstance(rows, list):
            return []
        ih_f = self.rule.get("infohash_field", "infohash")
        title_f = self.rule.get("title_field", "name")
        size_f = self.rule.get("size_field", "")
        out = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            ih = extract_infohash(str(r.get(ih_f) or "")) or ""
            if len(ih) != 40:
                continue
            size = parse_size(str(r.get(size_f) or "")) if size_f else 0
            out.append(SearchResult(ih, str(r.get(title_f) or ""), size,
                                    None, None, source=self.id))
            if len(out) >= _MAX_ITEMS:
                break
        return out


def load_rules(dir_path: Path) -> list[RuleSource]:
    """从目录加载全部 *.json 规则；非法规则跳过（不抛异常）。"""
    out: list[RuleSource] = []
    if not dir_path.is_dir():
        return out
    for p in sorted(dir_path.glob("*.json")):
        try:
            rule = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rule, dict) or not rule.get("id") or not rule.get("url"):
            continue
        try:
            out.append(RuleSource(rule))
        except (re.error, ValueError):
            continue
    return out
