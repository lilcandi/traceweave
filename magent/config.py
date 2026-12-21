"""全局配置：内置默认值 + 用户覆盖（数据目录下 config.json）。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    # PyInstaller 打包后：数据放 %LOCALAPPDATA%\magent，安装目录/Program Files 也可写
    ROOT = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "magent"
    DATA_DIR = ROOT
else:
    ROOT = Path(__file__).resolve().parent.parent
    DATA_DIR = ROOT / "data"

DB_PATH = DATA_DIR / "magnet.db"
CONFIG_PATH = DATA_DIR / "config.json"
STATS_PATH = DATA_DIR / "stats.json"
META_TMP_DIR = DATA_DIR / "meta_tmp"
DOWNLOAD_DIR = DATA_DIR / "downloads"  # 磁力/BT 内置下载器默认保存目录（v2.0）
ASSETS_DIR = Path(__file__).resolve().parent / "assets"

DEFAULTS = {
    "dht_port": 0,           # 0 = 随机可用端口
    "out_pps": 150,          # 主动爬取发包速率上限（包/秒）
    "routing_limit": 4096,   # 路由表容量
    "meta_concurrency": 24,  # 并发抓取元数据的种子数
    "meta_timeout": 90,      # 单个元数据抓取超时（秒）
    "meta_attempts": 2,      # 元数据抓取失败重试上限
    "id_rotate_sec": 240,    # node ID 轮换周期（秒），0=关闭；采样不同键空间区域
    "bep51_sampling": True,  # BEP-51 主动采样 infohash（从"等广播"变"主动索取"）
    "web_timeout": 12,       # 网络搜索源单源超时（秒）
    "web_sources": {},       # 搜索源启停覆盖：{源id: True/False}
    "use_headless": True,   # 无头浏览器模式：绕过 JS 挑战型源站（需 playwright）
    "dark_theme": True,      # 深色「夜网」主题（兼容旧配置键名）
    "maid_greeting": False,  # v3.0 默认关闭旧版女仆开场问候；开启可恢复经典风格
    "ai_endpoint": "",       # AI 摘要端点（OpenAI 兼容，如本地 Ollama http://localhost:11434）
    "ai_model": "",          # 模型名
    "ai_key": "",            # API Key（可空，本地模型不需要）
    "proxy": "",             # 网络代理（如 http://127.0.0.1:7890），留空=直连
    "health_check_on_startup": True,  # 启动时自动检测源连通性（底部状态栏）
    "ui_state": {},          # 窗口几何/列宽/上次选择的源·类型·排序（自动保存）
    "download_dir": "",      # 下载保存目录；留空=默认 DOWNLOAD_DIR（打包版 %LOCALAPPDATA%\\magent\\downloads）
    "download_max_concurrent": 3,       # 内置下载器同时下载任务数上限
    "download_seed_after_done": False,  # 下载完成后是否继续做种（默认关闭）
}


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    META_TMP_DIR.mkdir(parents=True, exist_ok=True)
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)


def load() -> dict:
    ensure_dirs()
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        try:
            user = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(user, dict):
                cfg.update({k: v for k, v in user.items() if k in DEFAULTS})
        except (ValueError, OSError):
            pass  # 配置损坏时回退默认值
    return cfg


def save(cfg: dict) -> None:
    ensure_dirs()
    CONFIG_PATH.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
    )
