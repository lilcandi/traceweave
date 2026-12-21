"""统一采集接口 + 旧 SearchSource 兼容层（v3.0）。

16 个磁力适配器一行不改，通过 LegacyMagnetAdapter 包装成 ResourceSource；
新类型源（字幕/网页/ed2k 等）直接实现同一个 search(ResourceQuery) 契约。
"""
from __future__ import annotations

from .base import SearchSource
from ..models import ResourceDict, ResourceEnvelope, ResourceQuery, magnet_resource


class LegacyMagnetAdapter:
    """把老 SearchSource 包装成统一 ResourceSource。"""

    def __init__(self, legacy: SearchSource):
        self.legacy = legacy
        self.id = legacy.id
        self.name = legacy.name
        self.kinds = ("magnet",)
        self.enabled_by_default = legacy.enabled_by_default
        self.need_proxy = legacy.need_proxy

    def search(self, q: ResourceQuery) -> ResourceEnvelope:
        if "magnet" not in q.kinds:
            return ResourceEnvelope()
        try:
            if q.cursor:
                rows = self.legacy.search_more(
                    q.text, page=int(q.cursor), timeout=q.timeout)
                cur = str(int(q.cursor) + 1)
            else:
                rows = self.legacy.search(q.text, timeout=q.timeout)
                cur = (str(self.legacy.initial_pages + 1)
                       if self.legacy.supports_more else "")
        except Exception as e:
            return ResourceEnvelope(error=f"{type(e).__name__}: {e}", partial=True)

        out: list[ResourceDict] = []
        for r in rows[:q.limit]:
            ih = (r.get("infohash") or "").lower()
            if len(ih) != 40:
                continue
            out.append(magnet_resource(
                ih, r.get("name") or "", r.get("total_size") or 0,
                r.get("seeders"), r.get("added"), source=self.id,
                **{k: v for k, v in r.items()
                   if k not in ("infohash", "name", "total_size", "seeders",
                                "added", "source")},
            ))
        return ResourceEnvelope(
            resources=out, next_cursor=cur,
            has_more=bool(cur) and getattr(self.legacy, "more_rounds", 0) > 0,
        )

    def probe(self, timeout: float = 10.0, proxy: str | None = None):
        return self.legacy.probe(timeout, proxy=proxy)


class SubtitleResourceSource:
    """字幕聚合：把现有 subs.py 的三站结果映射成统一资源（非磁力首个示例）。"""

    id = "subtitles"
    name = "字幕聚合"
    kinds = ("subtitle",)
    enabled_by_default = False   # 不默认参与"全部"，由搜索类型显式选择
    need_proxy = False

    def search(self, q: ResourceQuery) -> ResourceEnvelope:
        try:
            from . import subs
            rows = subs.search_all(q.text, timeout=q.timeout)[:q.limit]
        except Exception as e:
            return ResourceEnvelope(error=f"{type(e).__name__}: {e}", partial=True)
        out: list[ResourceDict] = []
        for r in rows:
            url = str(r.get("detail") or r.get("url") or "")
            out.append(ResourceDict(
                kind="subtitle", title=str(r.get("title") or ""),
                url=url, source=str(r.get("site") or self.id),
                native_id=url or str(r.get("title") or ""),
                summary="", tags=[str(r.get("lang", ""))] if r.get("lang") else [],
                metadata={k: v for k, v in r.items() if k not in ("title", "detail", "url")},
            ))
        return ResourceEnvelope(resources=out)


def build_resource_sources(legacy_sources: list[SearchSource]) -> list:
    """把全部老源包装成统一源 + 追加非磁力示例源。"""
    return [LegacyMagnetAdapter(s) for s in legacy_sources] + [SubtitleResourceSource()]
