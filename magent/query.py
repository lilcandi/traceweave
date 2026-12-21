"""布尔查询语法解析（v3.0 P0）：与/或/非、短语、字段过滤。

设计目标：把用户输入编译成两部分——
- FTS5 表达式（本地索引用）
- 源查询串（网络源不支持语法时降级为关键词列表）

支持语法：
  AND / OR / NOT、"精确短语"、-排除词、site:xxx、type:xxx
非法/空输入安全降级，不抛异常。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_TOKEN = re.compile(r'"[^"]+"|\S+')
_FIELD = re.compile(r"^(site|type|kind):(.+)$", re.I)


@dataclass(slots=True)
class ParsedQuery:
    raw: str
    include: list[str] = field(default_factory=list)   # 普通/短语词元
    exclude: list[str] = field(default_factory=list)   # -排除
    any_terms: list[str] = field(default_factory=list)  # OR 分支
    fields: dict[str, str] = field(default_factory=dict)
    fts5: str = ""       # 编译后的 FTS5 MATCH 表达式
    source_query: str = ""  # 发给网络源的降级查询串

    @property
    def is_empty(self) -> bool:
        return not (self.include or self.any_terms or self.fields)


def parse_query(text: str) -> ParsedQuery:
    """解析查询文本。不抛异常；非法 token 当普通词处理。"""
    raw = (text or "").strip()
    pq = ParsedQuery(raw=raw)
    tokens = _TOKEN.findall(raw)
    # 先扫是否有显式 OR：有则所有词元进 any_terms（任一命中即可），
    # 否则进 include（全部命中）。这是简化但一致的语义。
    has_or = any(t.upper() == "OR" for t in tokens)
    for tok in tokens:
        up = tok.upper()
        if up in ("AND", "OR", "NOT"):
            continue
        if tok.startswith("-") and len(tok) > 1:
            pq.exclude.append(_unquote(tok[1:]))
            continue
        m = _FIELD.match(tok)
        if m:
            pq.fields[m.group(1).lower()] = _unquote(m.group(2))
            continue
        term = _unquote(tok)
        if not term:
            continue
        (pq.any_terms if has_or else pq.include).append(term)
    pq.fts5 = _compile_fts5(pq)
    pq.source_query = " ".join(pq.include or pq.any_terms)
    return pq


def _unquote(s: str) -> str:
    return s[1:-1] if len(s) >= 2 and s[0] == s[-1] == '"' else s


def _esc(s: str) -> str:
    return s.replace('"', "")


def _compile_fts5(pq: ParsedQuery) -> str:
    parts = []
    if pq.include:
        parts.extend(f'"{_esc(t)}"*' for t in pq.include)
    if pq.any_terms:
        # FTS5 里 OR 必须显式写关键字；与 include 组合时用括号保证优先级
        or_expr = " OR ".join(f'"{_esc(t)}"*' for t in pq.any_terms)
        parts.append(f"({or_expr})" if parts else or_expr)
    for t in pq.exclude:
        parts.append(f'NOT "{_esc(t)}"*')
    return " ".join(parts)
