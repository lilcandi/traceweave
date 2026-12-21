"""结果可信度评分（v3.0 P0）：纯函数，无副作用，按信号加权。

信号来自现有数据，不引入 ML/外部 API：
- 多源佐证（同一 infohash 在多个源出现）+ 大权重
- 做种数（对数缩放，避免头部资源碾压）
- 近期发现（7 天内加分）
- 已知死站源减分（btsow/btmovi/heimacili 等）
"""
from __future__ import annotations

import math
import time

_DEAD_SOURCES = {"btsow", "btmovi", "heimacili"}


def score_result(r: dict, now: float | None = None) -> float:
    """返回 0-100 的可信度分数。同输入同输出（now 可注入便于测试）。"""
    now = now if now is not None else time.time()
    score = 40.0
    srcs = r.get("_sources")
    n_src = len(set(srcs)) if isinstance(srcs, (list, set, tuple)) else 1
    if n_src > 1:
        score += min(20.0, 6.0 * (n_src - 1))
    sd = r.get("seeders")
    if isinstance(sd, (int, float)) and sd > 0:
        score += min(18.0, 6.0 * math.log10(sd + 1))
    ts = r.get("added") or r.get("discovered_at") or 0
    if ts and now - ts < 7 * 86400:
        score += 8.0
    src = str(r.get("source") or "")
    if src in _DEAD_SOURCES:
        score -= 25.0
    if r.get("infohash") in (r.get("_favs") or ()):
        score += 5.0
    return max(0.0, min(100.0, round(score, 1)))


def score_label(score: float) -> str:
    if score >= 75:
        return "★★★★★"
    if score >= 60:
        return "★★★★☆"
    if score >= 45:
        return "★★★☆☆"
    if score >= 30:
        return "★★☆☆☆"
    return "★☆☆☆☆"
