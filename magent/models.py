"""v3 统一资源模型：所有被发现的互联网信息的通用表达。

设计原则（见 RESEARCH_v3_architecture.md）：
- 磁力、网页、文章、字幕、ed2k、网站等都是 Resource，kind 是开放字符串集合。
- 磁力资源必须同时带 infohash/name 兼容键，让现有 UI/存储零改动继续工作。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypedDict


class ResourceDict(TypedDict, total=False):
    """统一资源字典。所有 ResourceSource 都返回这种结构的列表。"""
    kind: str                  # magnet / ed2k / web_page / article / subtitle / site / dht_node
    title: str                 # 统一标题
    name: str                  # 兼容键：磁力资源的显示名（同 title）
    url: str                   # magnet:/ed2k:/http(s):// 统一存放
    source: str                # 来源适配器 id（如 apibay / dht / subhd）
    native_id: str             # 源内唯一键：infohash / ed2k hash / 文章 id / URL
    infohash: str              # 兼容键：磁力资源的 40 位 hex
    total_size: int            # 兼容键：文件大小（字节）
    seeders: int | None        # 兼容键：做种数
    added: int | None          # 兼容键：发现时间戳
    summary: str               # 摘要/正文片段（进 FTS）
    tags: list[str]            # 标签
    metadata: dict[str, Any]   # 类型特有字段（不进 FTS）


@dataclass(slots=True)
class ResourceQuery:
    """统一查询请求：文本 + 类型过滤 + 预算 + 续爬游标。"""
    text: str = ""
    kinds: tuple[str, ...] = ("magnet",)   # 空元组 = 全部类型
    limit: int = 50
    timeout: float = 12.0
    since: int | None = None               # 增量：只要此时间之后更新的
    cursor: str = ""                       # 分页/续爬位点
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ResourceEnvelope:
    """统一返回：资源 + 续爬信息 + 诊断（异常不抛出，放在 error 里）。"""
    resources: list[ResourceDict] = field(default_factory=list)
    next_cursor: str = ""
    has_more: bool = False
    partial: bool = False      # 超时/失败但有部分结果
    error: str = ""            # 错误摘要，不抛给 UI
    stats: dict[str, Any] = field(default_factory=dict)


def magnet_resource(ih: str, name: str, size: int = 0, seeders: int | None = None,
                    added: int | None = None, source: str = "", **extra) -> ResourceDict:
    """构造磁力资源的兼容助手：统一键 + 老 SearchResult 键同时给全。"""
    ih = (ih or "").lower()
    meta = {k: v for k, v in extra.items() if v is not None}
    return ResourceDict(
        kind="magnet", title=name, name=name,
        url=f"magnet:?xt=urn:btih:{ih}" if len(ih) == 40 else "",
        source=source, native_id=ih, infohash=ih,
        total_size=size, seeders=seeders, added=added,
        tags=[], metadata=meta,
    )
