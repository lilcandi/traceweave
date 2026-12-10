"""结果缩略图/预览图：按 infohash 与名称查询免费图源，磁盘缓存。

图源链（按精度排序）：
1. whatslink.info —— magnet.pics 背后的公开 API，按 infohash 返回视频截图（最精准）
2. TVMaze —— 按标题返回剧集海报（无需 API Key）
缓存于 data/thumbs/（打包版 %LOCALAPPDATA%/magent/thumbs）。
"""
from __future__ import annotations

import hashlib
import json
import os.path
import re
import urllib.parse

from . import config
from .sources.base import SearchSource

CACHE_DIR = config.DATA_DIR / "thumbs"
_memory: dict[str, str | None] = {}  # 进程内缓存：缓存键 → 本地路径 | None
_MEMORY_CAP = 5000


def _memo_put(key: str, val: str | None) -> None:
    _memory[key] = val
    while len(_memory) > _MEMORY_CAP:
        _memory.pop(next(iter(_memory)))

_SEASON_MARK = re.compile(
    r"(S\d{1,2}\s*E\d{1,3}|S\d{1,2}(?![a-zA-Z0-9])|\bSeason\s*\d+|第\s*[一二三四五六七八九十\d]+\s*[季部集])",
    re.I)
_BRACKETS = re.compile(r"[\[【(（]([^\]】)）]*)[\]】)）]")
_NOISE = re.compile(
    r"\b(1080p|720p|2160p|4k|uhd|bluray|blu-ray|web-?dl|webrip|hdtv|x264|x265|"
    r"h\.?26[45]|hevc|aac|ac3|ddp?5\.1|truehd|atmos|hdr10?|dolby|vision|dv|"
    r"remux|repack|proper|internal|extended|imax|10bit|8bit|hi10p|dual|chn|"
    r"国语|粤语|中字|中英双字|简繁|字幕|简体|繁体|无水印|高清|完整版)\b|\b(19|20)\d{2}\b",
    re.I)
_IMG_MAGIC = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"RIFF")


def clean_title(name: str) -> str:
    """从种子名提取适合海报查询的纯标题。"""
    t = (name or "").strip()
    t = re.sub(r"\.(mp4|mkv|avi|rmvb|ts|iso|wmv|flv|mov|m2ts|mpg)$", "", t, flags=re.I)
    t = t.replace(".", " ").replace("_", " ")
    t = _BRACKETS.sub(" ", t)
    m = _SEASON_MARK.search(t)
    if m:
        t = t[:m.start()]  # 剧集取季前面的主标题
    t = _NOISE.sub(" ", t, count=0)
    t = re.sub(r"\s+", " ", t).strip(" -–—·")
    return t


def _cache_path(key: str):
    return CACHE_DIR / f"{hashlib.sha1(key.encode('utf-8')).hexdigest()[:20]}.img"


def _cache_lookup(key: str) -> str | None:
    p = _cache_path(key)
    if p.exists() and p.stat().st_size > 512:
        return str(p)
    return None


def _download(url: str, key: str, timeout: float) -> str | None:
    try:
        data = SearchSource.http_get_bytes(url, timeout)
    except OSError:
        return None
    if len(data) < 512 or not any(data.startswith(m) or m in data[:16] for m in _IMG_MAGIC):
        return None  # 非图片内容
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    p = _cache_path(key)
    p.write_bytes(data)
    return str(p)


def _whatslink(infohash: str, timeout: float) -> str | None:
    """whatslink.info：magnet.pics 背后的截图 API，按 infohash 精准命中。"""
    magnet = f"magnet:?xt=urn:btih:{infohash}"
    url = "https://whatslink.info/api/v1/link?url=" + urllib.parse.quote(magnet, safe="")
    try:
        data = json.loads(SearchSource._http_get(url, timeout))
    except (ValueError, OSError):
        return None
    if data.get("type") == "UNKNOWN":
        return None  # 该站尚未索引此资源
    for shot in data.get("screenshots") or []:
        src = shot.get("screenshot")
        if src:
            got = _download(src, f"ih:{infohash}", timeout)
            if got:
                return got
    return None


def _tvmaze(title: str, timeout: float) -> str | None:
    """TVMaze（免费无 Key）：剧集海报。"""
    url = "https://api.tvmaze.com/search/shows?q=" + urllib.parse.quote(title)
    try:
        arr = json.loads(SearchSource._http_get(url, timeout))
    except (ValueError, OSError):
        return None
    for item in arr if isinstance(arr, list) else []:
        show = item.get("show") or {}
        image = show.get("image") or {}
        src = image.get("medium") or image.get("original")
        if not src:
            continue
        got = _download(src, f"name:{title}", timeout)
        if got:
            return got
    return None


PROVIDERS = [_tvmaze]          # 按名称的海报源
HASH_PROVIDERS = [_whatslink]  # 按 infohash 的截图源（优先级最高）


def get_thumb(name: str, infohash: str | None = None, timeout: float = 8.0) -> str | None:
    """返回本地缓存图片路径；找不到/网络失败返回 None（绝不抛异常）。

    有 infohash 时先走 whatslink（按哈希精准匹配视频截图），
    失败再退回按名称的 TVMaze 剧集海报。
    """
    ih = (infohash or "").lower()
    if len(ih) == 40:
        if ih in _memory:
            p = _memory[ih]
            if p is None:
                return None  # 负缓存：近期确认无图
            if os.path.exists(p):
                return p
            _memory.pop(ih, None)  # 缓存文件被清理：清掉死路径重新获取
        disk = _cache_lookup(f"ih:{ih}")
        if disk:
            _memo_put(ih, disk)
            return disk
        for provider in HASH_PROVIDERS:
            try:
                path = provider(ih, timeout)
            except Exception:
                path = None
            if path:
                _memo_put(ih, path)
                return path

    title = clean_title(name)
    if len(title) < 3:
        return None
    if title in _memory:
        p = _memory[title]
        if p is None:
            return None  # 负缓存：近期确认无图
        if os.path.exists(p):
            return p
        _memory.pop(title, None)  # 缓存文件被清理：清掉死路径重新获取
    disk = _cache_lookup(f"name:{title}")
    if disk:
        _memo_put(title, disk)
        return disk
    path = None
    for provider in PROVIDERS:
        try:
            path = provider(title, timeout)
        except Exception:
            path = None
        if path:
            break
    _memo_put(title, path)
    return path
