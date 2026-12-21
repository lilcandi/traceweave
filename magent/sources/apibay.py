"""The Pirate Bay 数据源（apibay.org 官方 JSON API）。

注意：q.php 在无匹配时会退化为返回"最新种子列表"，必须做相关性过滤，
否则中文查询会得到一堆无关结果。
"""
from __future__ import annotations

import json
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from .base import SearchResult, SearchSource

_TOKEN_LATIN = re.compile(r"[a-z0-9]{2,}")
_TOKEN_CJK = re.compile(r"[\u4e00-\u9fff]{2,}")


def _normalize(name: str) -> str:
    return re.sub(r"[._\-[\]()]+", " ", (name or "").lower())


def _relevant(name: str, latin: list[str], cjk: list[str]) -> bool:
    """名称需同时包含全部拉丁词元与全部中文片段；无词元时放行。"""
    if not latin and not cjk:
        return True
    norm = _normalize(name)
    return all(t in norm for t in latin) and all(s in name.lower() for s in cjk)


class ApibaySource(SearchSource):
    id = "apibay"
    name = "海盗湾 (TPB)"
    enabled_by_default = True
    need_proxy = False  # S-6: README 实测结论——不挂代理可直连
    probe_url = "https://apibay.org/q.php?q=test"
    probe_marker = '"name"'
    site_url = "https://thepiratebay.org"

    def search(self, query: str, timeout: float = 12.0) -> list:
        q = query.strip()
        if not q:
            return []
        # 中文查询：TPB 索引以英文标题为主，但仍有中文标题资源，
        # 原词与英译**并行**各查一次再合并（否则串行等翻译反而更慢）
        queries = [q]
        try:
            from .. import zh2en
            translated = zh2en.translate_zh2en(q, timeout=5.0)
        except Exception:
            translated = None
        if translated and translated.strip().lower() != q.lower():
            queries.append(translated)
        if len(queries) == 1:
            return self._fetch(q, timeout)
        with ThreadPoolExecutor(max_workers=len(queries),
                                thread_name_prefix="apibay-q") as pool:
            fetched = list(pool.map(lambda x: self._fetch(x, timeout), queries))
        out: dict[str, SearchResult] = {}
        for rows in fetched:
            for r in rows:
                out.setdefault(r["infohash"], r)  # 先到先得，按 infohash 去重
                if len(out) >= 100:
                    return list(out.values())
        return list(out.values())

    def _fetch(self, q: str, timeout: float) -> list:
        # 必须用 quote_plus：apibay 的 q.php 对 %20 编码会间歇性返回
        # 哨兵行 "No results returned"（实测 "wandering earth" 0 条 vs
        # "wandering+earth" 60 条），+ 编码稳定。
        url = "https://apibay.org/q.php?" + urllib.parse.urlencode({"q": q})
        try:
            rows = json.loads(self._http_get(url, timeout))
        except (ValueError, OSError):
            return []
        if not isinstance(rows, list):
            return []
        latin = _TOKEN_LATIN.findall(q.lower())
        cjk = _TOKEN_CJK.findall(q.lower())
        out = []
        for r in rows:
            name = r.get("name") or ""
            if not name or not _relevant(name, latin, cjk):
                continue
            try:
                size = int(r.get("size") or 0)
                seeders = int(r.get("seeders") or 0)
                added = int(r.get("added") or 0) or None
            except ValueError:
                continue
            infohash = (r.get("info_hash") or "").lower()
            # 全 0 infohash = q.php 的"无结果"哨兵行（name 恒为 "No results
            # returned"）；入库后会变成永远抓不到元数据的僵尸任务。
            if len(infohash) != 40 or infohash == "0" * 40:
                continue
            out.append(SearchResult(infohash, name, size, seeders, added,
                                    source=self.id))
            if len(out) >= 100:
                break
        return out
