"""搜索源注册表：内置源清单 + 按配置/选择过滤。"""
from __future__ import annotations

from .apibay import ApibaySource
from .bitsearch import BitsearchSource
from .btsow import BtsowSource
from .dmhy import DmhySource
from .heimabo import HeimaSource
from .knaben import KnabenSource
from .nyaa import NyaaSource
from .protected_sites import BtmoviSource, HeimaciliSource
from .solid import SolidTorrentsSource
from .yts import YtsSource
from .zero_cili import WujiSource

SOURCES = [
    ApibaySource(), WujiSource(), HeimaSource(), NyaaSource(), DmhySource(),
    BitsearchSource(), SolidTorrentsSource(), KnabenSource(), YtsSource(),
    BtsowSource(), BtmoviSource(), HeimaciliSource(),
]

LOCAL = "local"
ALL = "all"

RUNTIME = {"headless": False}


def is_enabled(source, cfg: dict) -> bool:
    return bool(cfg.get("web_sources", {}).get(source.id, source.enabled_by_default))


def select(cfg: dict, key: str) -> list:
    """key: all=全部启用源 / local=仅本地 / 其他=指定源 id（无视启停开关）。"""
    if key == LOCAL:
        return []
    if key == ALL:
        return [s for s in SOURCES if is_enabled(s, cfg)]
    return [s for s in SOURCES if s.id == key]
