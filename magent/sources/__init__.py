"""搜索源注册表：内置源清单 + 按配置/选择过滤。"""
from __future__ import annotations

from .animegarden import AnimeGardenSource
from .animetosho import AnimeToshoSource
from .base import RUNTIME                     # 唯一真相源：headless + auto_proxy
from .apibay import ApibaySource
from .bitsearch import BitsearchSource
from .btsow import BtsowSource
from .dmhy import DmhySource
from .eztv import EztvSource
from .heimabo import HeimaSource
from .knaben import KnabenSource
from .nyaa import NyaaSource
from .protected_sites import BtmoviSource, HeimaciliSource
from .solid import SolidTorrentsSource
from .torrents_csv import TorrentsCsvSource
from .yts import YtsSource
from .zero_cili import WujiSource

SOURCES = [
    ApibaySource(), WujiSource(), HeimaSource(), TorrentsCsvSource(),
    AnimeGardenSource(), AnimeToshoSource(), EztvSource(),
    NyaaSource(), DmhySource(),
    BitsearchSource(), SolidTorrentsSource(), KnabenSource(), YtsSource(),
    BtsowSource(), BtmoviSource(), HeimaciliSource(),
]

# v3.0 阶段4：加载用户自定义规则包（data/rules/*.json），纯声明式配置。
# 目录不存在或规则非法时静默跳过，绝不影响内置源。
try:
    from .. import config as _config
    from ..rules import load_rules as _load_rules
    SOURCES.extend(_load_rules(_config.DATA_DIR / "rules"))
except Exception:
    pass

LOCAL = "local"
ALL = "all"



def is_enabled(source, cfg: dict) -> bool:
    return bool(cfg.get("web_sources", {}).get(source.id, source.enabled_by_default))


def select(cfg: dict, key: str) -> list:
    """key: all=全部启用源 / local=仅本地 / 其他=指定源 id（无视启停开关）。

    S-6：“全部源”聚合时，若源声明 need_proxy=True 且当前未配置代理，
    从默认聚合里排除——避免“状态栏显示 9 个源在搜，实际只有 3 个连得通”
    的落差；用户仍可在源下拉框里单独选中该源（走下面按 id 精确匹配的
    分支，不受这条过滤影响）。
    """
    if key == LOCAL:
        return []
    if key == ALL:
        proxy = (cfg.get("proxy") or "").strip() or RUNTIME.get("auto_proxy", "")
        return [s for s in SOURCES if is_enabled(s, cfg)
                and not (getattr(s, "need_proxy", False) and not proxy)]
    return [s for s in SOURCES if s.id == key]
