"""中文→英文标题翻译桥（MyMemory 免费接口，无 Key）。

用途：中文片名查询时，海盗湾等英文索引站需要英文标题。
翻译结果带磁盘缓存（data/zh2en.json），失败返回 None 并优雅降级。
"""
from __future__ import annotations

import json
import threading
import urllib.parse

from . import config
from .sources.base import SearchSource

_MEM: dict[str, str | None] = {}
_lock = threading.Lock()
_cache_file = config.DATA_DIR / "zh2en.json"


def _load_disk() -> None:
    try:
        if _cache_file.exists():
            data = json.loads(_cache_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _MEM.update({k: v for k, v in data.items() if isinstance(v, str)})
    except (ValueError, OSError):
        pass


def _save_disk() -> None:
    try:
        config.ensure_dirs()
        _cache_file.write_text(
            json.dumps({k: v for k, v in _MEM.items() if v}, ensure_ascii=False),
            encoding="utf-8")
    except (OSError, TypeError):
        pass


def has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text or "")


def translate_zh2en(text: str, timeout: float = 5.0) -> str | None:
    """中文短语 → 英文；无中文/失败/超时返回 None。"""
    if not has_cjk(text):
        return None
    with _lock:
        if not _MEM:
            _load_disk()
        if text in _MEM:
            return _MEM[text]
    try:
        url = ("https://api.mymemory.translated.net/get?"
               + urllib.parse.urlencode({"q": text, "langpair": "zh-CN|en"}))
        data = json.loads(SearchSource._http_get(url, timeout))
        translated = ((data.get("responseData") or {}).get("translatedText") or "").strip()
        if not translated or "MYMEMORY WARNING" in translated.upper():
            with _lock:
                _MEM[text] = None
            return None
        with _lock:
            _MEM[text] = translated
        _save_disk()  # 写盘在锁外：串行化所有等待线程的只有内存表，不该有磁盘 IO
        return translated
    except (ValueError, OSError):
        return None
