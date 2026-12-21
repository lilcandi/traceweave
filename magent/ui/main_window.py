"""蛛丝马迹 / TraceWeave 主窗口：多维搜索 / 结果管理 / 爬虫控制 / 下载。

v3.0 起产品定位为「互联网的蜘蛛网」：广泛、深度、多维度地检索与挖掘
磁力、网页、文章、网站等信息。代码包名 magent 为历史兼容保留。

爬虫管线以线程形式内嵌运行（打包 exe 后无 python 解释器可调，
子进程方案仅在源码开发模式下有意义）。
"""
from __future__ import annotations

import csv
import json
import logging
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import (
    QAbstractTableModel, QModelIndex, Qt, QTimer, QUrl, Signal,
)
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
    QProgressBar, QPushButton, QScrollArea, QSpinBox, QSplitter,
    QTableView, QTabWidget, QToolButton,
    QVBoxLayout, QWidget,
)

from .. import config, downloader, health, magnet, sources, thumbs, theme
from .. import headless as headless_mod
from ..pipeline import Pipeline
from ..sources.base import (
    _set_thread_auto_proxy,
    pop_network_error_flag,
    reset_network_error_flag,
    set_proxy as set_network_proxy,
)
from ..storage import Storage, TYPE_FILTERS
from .download_dialog import DownloadDialog
from .ed2k_window import Ed2kWindow
from .health_dialog import HealthDialog
from .javdb_window import JavdbWindow
from .subs_dialog import SubsDialog
from .ultra_dialog import UltraDialog

COLS = ["名称", "大小", "热度", "来源", "发现时间", "infohash"]
# 导出列必须与写出的值**逐列对应**：曾出现表头 7 列、数据 8 列，
# 导致「来源/时间/infohash」整体错位。改动时两边一起改，测试锁死。
EXPORT_COLS = ["名称", "大小(字节)", "类型", "来源", "做种数", "发现时间",
               "infohash", "磁力链接"]
FAV_KEY = "__fav__"     # 源下拉框里的「收藏夹」
CRAWL_INTERVAL_MS = 2000
SRC_COOLDOWN_SEC = 300  # 连续失败源暂停参与的冷却时长
SRC_HARD_GRACE = 10.0   # 单源硬超时 = web_timeout + 该值（多镜像轮询的兜底）
# S-1：搜索结果的 err 字段里用这个前缀标记“命中过网络层异常”（即便源内部
# try/except 把它吞成了空列表、没有向上抛异常），与真正的空 err 串区分开
_NET_UNREACHABLE_MARK = "__NET_UNREACHABLE__"

log = logging.getLogger(__name__)


class TorrentModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.visited: set = set()   # 已点击（复制过磁力）的 infohash
        self.favs: set = set()      # 已收藏的 infohash（名称前显示 ★）

    def update_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def mark_visited(self, infohash: str) -> None:
        """标记已点击并刷新对应行显示（✓ + 灰色）。"""
        if not infohash or infohash in self.visited:
            return
        self.visited.add(infohash)
        self.beginResetModel()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(COLS)

    def headerData(self, sec, orient, role=Qt.DisplayRole):
        if orient == Qt.Horizontal and role == Qt.DisplayRole:
            return COLS[sec]
        return None

    def sort(self, column, order=Qt.AscendingOrder):
        keys = {
            0: lambda r: (r.get("name") or "").lower(),
            1: lambda r: r.get("total_size") or 0,
            2: lambda r: r.get("seeders") if r.get("seeders") is not None else -1,
            3: lambda r: (r.get("source") or "").lower(),
            4: lambda r: r.get("discovered_at") or 0,
            5: lambda r: r.get("infohash") or "",
        }
        key = keys.get(column)
        if key is None:
            return
        self.beginResetModel()
        self.rows.sort(key=key, reverse=order == Qt.DescendingOrder)
        self.endResetModel()

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        r = self.rows[index.row()]
        col = index.column()
        if role == Qt.DisplayRole:
            if col == 0:
                name = r["name"] or "（未知名称）"
                if r.get("infohash") in self.favs:
                    name = "★ " + name
                if (r.get("_variants") or 1) > 1:
                    name += f"  [+{r['_variants'] - 1} 版本]"
                if r.get("infohash") in self.visited:
                    return "✓ " + name
                return name
            if col == 1:
                size = r.get("total_size") or 0
                return _human(size) if size else "—"
            if col == 2:
                sd = r.get("seeders")
                return "?" if sd is None else str(sd)
            if col == 3:
                src = r.get("source") or ""
                return {"dht": "本地·DHT", "manual": "本地·导入"}.get(src, src)
            if col == 4:
                return time_str(r.get("discovered_at"))
            if col == 5:
                return r["infohash"]
        if role == Qt.ToolTipRole and col == 0:
            tip = r["name"]
            if r.get("infohash") in self.visited:
                tip = "✓ 已点击过\n" + tip
            return tip
        if role == Qt.ForegroundRole and col == 0:
            if r.get("infohash") in self.visited:
                return QColor("#8e8e99")  # 点击过的置灰（深浅主题都可见）
        return None


_GROUP_NOISE = __import__("re").compile(
    r"\b(2160p|1080p|720p|480p|4k|uhd|hdr|x26[45]|h\.?26[45]|hevc|web-?dl|webrip|bluray|"
    r"brrip|remux|aac|dts|ddp?5\.1|10bit|proper|repack)\b|[\[\]【】()（）._\-]+",
    __import__("re").I)


def group_key(name: str) -> str:
    """同名归并键：去掉分辨率/编码/符号等版本噪声后取前 40 字。"""
    k = _GROUP_NOISE.sub(" ", (name or "").lower())
    return " ".join(k.split())[:40]


def group_rows(rows: list) -> list:
    """按 group_key 归并，每组保留做种最多的一条，并标注 _variants 数量。"""
    best: dict = {}
    count: dict = {}
    order: list = []
    for r in rows:
        k = group_key(r.get("name") or "") or r.get("infohash")
        count[k] = count.get(k, 0) + 1
        cur = best.get(k)
        if cur is None:
            order.append(k)
            best[k] = r
        elif (r.get("seeders") or -1) > (cur.get("seeders") or -1):
            best[k] = r
    out = []
    for k in order:
        r = dict(best[k])
        r["_variants"] = count[k]
        out.append(r)
    return out


def _human(n) -> str:
    n = n or 0
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}PB"


def time_str(ts: int) -> str:
    import time as _t
    return _t.strftime("%Y-%m-%d", _t.localtime(ts)) if ts else ""


def _call_bounded(fn, timeout: float, result_holder: dict | None = None):
    """在独立守护线程里执行 fn，超过 timeout 就放弃等待。

    urllib 的 timeout 只覆盖 socket 读写：DNS 解析、多个镜像域轮换和
    两段式详情串行抓取都不受它约束。实测被黑洞的源（btsow）能把一次
    search 拖到 60s 以上，界面「搜索中 源 n/11」长时间不结束。
    线程无法强杀，这里只是不再等它；调用方按失败熔断，不会重复踩坑。

    S-1：result_holder（可选）回传“本次调用是否命中过网络层异常”——
    该标志位是线程本地变量，必须在真正发起网络请求的这个独立线程里
    读取才有意义，调用方线程读不到，所以通过这个共享 box 透传。
    """
    box: dict = {}
    done = threading.Event()

    def _run():
        reset_network_error_flag()
        try:
            box["value"] = fn()
        except Exception as e:   # 源适配器的异常要原样带回调用方统计
            box["error"] = e
        finally:
            box["net_err"] = pop_network_error_flag()
            done.set()

    threading.Thread(target=_run, name="src-call", daemon=True).start()
    if not done.wait(timeout):
        raise TimeoutError(f"源响应超过 {timeout:.0f}s，已放弃")
    if result_holder is not None:
        result_holder["net_err"] = box.get("net_err", False)
    if "error" in box:
        raise box["error"]
    return box.get("value")


class SettingsDialog(QDialog):
    """UI-1：原先一条 QFormLayout 把 DHT 参数/网络/界面/12 个源开关全堆在一起，
    源开关还要重复 12 次相同的"网络搜索源"行标签——改成四个分区 Tab，
    源开关单独放进一个可滚动列表，不再逐行重复标签。
    """

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置（保存后下次启动爬虫生效）")
        self.cfg = cfg
        self.resize(460, 420)
        root = QVBoxLayout(self)

        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        # ---------- 网络与代理 ----------
        net_tab = QWidget()
        net_form = QFormLayout(net_tab)
        self.proxy_edit = QLineEdit(cfg.get("proxy", ""),
                                    placeholderText="留空=直连；如 http://127.0.0.1:7890")
        net_form.addRow("网络代理（被墙源站走此代理）", self.proxy_edit)
        self.headless_cb = QCheckBox("启用无头浏览器渲染（BTSOW 等 JS 站点必需）")
        self.headless_cb.setChecked(bool(cfg.get("use_headless")))
        self.headless_cb.setToolTip(
            "开启后，BTSOW 等依赖 JavaScript 渲染的站点改用浏览器内核抓取"
            "（较慢但能出结果）；关闭则仅走普通 HTTP。")
        net_form.addRow("无头浏览器", self.headless_cb)
        self.health_start_cb = QCheckBox("启动时自动检测源连通性（底部状态栏）")
        self.health_start_cb.setChecked(bool(cfg.get("health_check_on_startup", True)))
        self.health_start_cb.setToolTip("关闭后可在底部状态栏点「重试」手动检测")
        net_form.addRow("源状态检测", self.health_start_cb)
        tabs.addTab(net_tab, "网络与代理")

        # ---------- DHT 引擎参数 ----------
        dht_tab = QWidget()
        dht_form = QFormLayout(dht_tab)
        self.port = QSpinBox(); self.port.setRange(0, 65535)
        self.port.setValue(int(cfg["dht_port"]))
        self.pps = QSpinBox(); self.pps.setRange(0, 2000)
        self.pps.setValue(int(cfg["out_pps"]))
        self.conc = QSpinBox(); self.conc.setRange(1, 200)
        self.conc.setValue(int(cfg["meta_concurrency"]))
        self.timeout = QSpinBox(); self.timeout.setRange(10, 600)
        self.timeout.setValue(int(cfg["meta_timeout"]))
        dht_form.addRow("DHT 端口（0=随机）", self.port)
        dht_form.addRow("主动发包速率（包/秒）", self.pps)
        dht_form.addRow("元数据并发数", self.conc)
        dht_form.addRow("元数据超时（秒）", self.timeout)
        self.bep51_cb = QCheckBox("BEP-51 主动采样（主动向 DHT 节点索取 infohash）")
        self.bep51_cb.setChecked(bool(cfg.get("bep51_sampling", True)))
        self.bep51_cb.setToolTip("关闭后仅被动嗅探；开启后每 60s 向路由表节点索取样本，"
                                 "能显著提升冷门资源的发现量（对 DHT 友好，有退避）")
        dht_form.addRow("主动采样", self.bep51_cb)
        tabs.addTab(dht_tab, "DHT 引擎参数")

        # ---------- 搜索源开关 ----------
        src_tab = QWidget()
        src_v = QVBoxLayout(src_tab)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        src_list_widget = QWidget()
        src_list_v = QVBoxLayout(src_list_widget)
        self.src_checks: list[tuple[str, QCheckBox]] = []
        for s in sources.SOURCES:
            label = f"{s.name}（{s.id}）" + ("　需代理" if getattr(s, "need_proxy", False) else "")
            cb = QCheckBox(label)
            cb.setChecked(bool(cfg.get("web_sources", {}).get(s.id, s.enabled_by_default)))
            self.src_checks.append((s.id, cb))
            src_list_v.addWidget(cb)
        src_list_v.addStretch(1)
        scroll.setWidget(src_list_widget)
        src_v.addWidget(scroll)
        tabs.addTab(src_tab, f"搜索源开关（{len(sources.SOURCES)} 个）")

        # ---------- 界面与行为 ----------
        ui_tab = QWidget()
        ui_form = QFormLayout(ui_tab)
        self.dark_cb = QCheckBox("深色主题（夜网）")
        self.maid_greeting_cb = QCheckBox("经典女仆开场问候（v2 风格）")
        self.maid_greeting_cb.setChecked(bool(cfg.get("maid_greeting", False)))
        self.maid_greeting_cb.setToolTip("开启后启动时显示 v2 的「主人欢迎回来」问候语；默认关闭")
        self.dark_cb.setChecked(bool(cfg.get("dark_theme", True)))
        ui_form.addRow("界面主题", self.dark_cb)
        ui_form.addRow("怀旧选项", self.maid_greeting_cb)
        self.ai_endpoint_edit = QLineEdit(
            cfg.get("ai_endpoint", ""),
            placeholderText="留空=关闭 AI 摘要；如 http://localhost:11434（Ollama）")
        self.ai_model_edit = QLineEdit(cfg.get("ai_model", ""),
                                        placeholderText="模型名，如 qwen2.5 或 gpt-4o-mini")
        self.ai_key_edit = QLineEdit(cfg.get("ai_key", ""),
                                     placeholderText="API Key（本地模型可留空）")
        self.ai_key_edit.setEchoMode(QLineEdit.Password)
        ui_form.addRow("AI 摘要端点", self.ai_endpoint_edit)
        ui_form.addRow("AI 模型", self.ai_model_edit)
        ui_form.addRow("AI Key", self.ai_key_edit)
        tabs.addTab(ui_tab, "界面与行为")

        # ---------- 下载（v2.0 内置下载器） ----------
        dl_tab = QWidget()
        dl_form = QFormLayout(dl_tab)
        default_dl_dir = str(config.DOWNLOAD_DIR)
        dl_dir_row = QWidget()
        dl_dir_h = QHBoxLayout(dl_dir_row)
        dl_dir_h.setContentsMargins(0, 0, 0, 0)
        self.download_dir_edit = QLineEdit(
            cfg.get("download_dir", ""),
            placeholderText=f"留空=默认 {default_dl_dir}")
        dl_browse_btn = QPushButton("浏览…")

        def _browse_download_dir() -> None:
            d = QFileDialog.getExistingDirectory(
                self, "选择下载保存目录",
                self.download_dir_edit.text() or default_dl_dir)
            if d:
                self.download_dir_edit.setText(d)
        dl_browse_btn.clicked.connect(_browse_download_dir)
        dl_dir_h.addWidget(self.download_dir_edit, 1)
        dl_dir_h.addWidget(dl_browse_btn)
        dl_form.addRow("下载保存目录", dl_dir_row)
        self.download_conc = QSpinBox()
        self.download_conc.setRange(1, 20)
        self.download_conc.setValue(int(cfg.get("download_max_concurrent", 3)))
        dl_form.addRow("最大并发下载数", self.download_conc)
        self.seed_after_done_cb = QCheckBox("下载完成后继续做种（默认关闭）")
        self.seed_after_done_cb.setChecked(bool(cfg.get("download_seed_after_done", False)))
        dl_form.addRow("做种", self.seed_after_done_cb)
        tabs.addTab(dl_tab, "下载")

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)


class MainWindow(QMainWindow):
    crawler_stopped = Signal()
    search_done = Signal(int, str, list, str)  # token, 源id, 结果, 错误
    more_done = Signal(int, str, list, str)    # 继续搜索的增量结果
    thumb_ready = Signal(int, str)             # token, 本地图片路径（空=未找到）
    status_done = Signal(bool, str)            # 后台任务结果 → 状态栏
    health_done = Signal(int, str, str, str)   # token, 源id, 状态(ok/proxy/fail), 详情

    def __init__(self):
        super().__init__()
        self.setWindowTitle("🕸 蛛丝马迹 · TraceWeave — 互联网线索织网器")
        self.resize(1180, 640)
        self.cfg = config.load()
        self.storage = Storage(config.DB_PATH)
        self.model = TorrentModel()
        self.model.visited = self.storage.visited_set()
        self.model.favs = self.storage.favorite_set()
        self._pipeline: Pipeline | None = None
        set_network_proxy(self.cfg.get("proxy", ""))
        # 自动代理探测：用户没配代理时探测本机系统代理/常见端口，
        # 只给 need_proxy=True 的源使用（见 _web_search/_health_task 的线程注入）
        sources.RUNTIME["auto_proxy"] = ""
        if not (self.cfg.get("proxy") or "").strip():
            try:
                from ..proxy_detect import detect_proxy
                sources.RUNTIME["auto_proxy"] = detect_proxy()
            except Exception:
                pass
        sources.RUNTIME["headless"] = bool(self.cfg.get("use_headless"))
        self._search_token = 0
        self._prev_token = 0
        self._merged: list[dict] = []
        self._seen: set[str] = set()
        self._pending = 0
        self._done = 0
        self._failed: list[str] = []
        self._unreachable: list[str] = []   # S-1: 命中过网络层异常的源（哪怕源自己吞掉了异常）
        self._proxy_excluded: list[str] = []  # S-2: 因未配代理被排除出默认聚合的源
        self._more_rounds: dict[str, int] = {}
        self._more_page: dict[str, int] = {}
        self._more_busy = 0
        self._more_added = 0
        self._size_filter = (0, None)   # (最小GB, 最大GB|None)
        self._time_filter = 0           # 秒；0=不限
        self._result_limit = 200        # 结果条数上限（50-1999）
        self._pending_ultra = False
        # 源熔断冷却：连续失败/耗尽超时仍 0 结果的源暂停参与 SRC_COOLDOWN_SEC，
        # 死站不再每次搜索都白等一个完整超时（结果为空的快速源不受影响）
        self._src_cooldown: dict[str, float] = {}
        # 搜索源并发池：网络 IO 为主，放宽到 16 让全部源真正并行
        self._pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="web-src")
        # 源状态栏：独立线程池，避免与搜索抢并发
        self._health_token = 0
        self._health_state: dict[str, str] = {}   # 源id → ok/proxy/fail/checking
        self._health_pool = ThreadPoolExecutor(max_workers=8,
                                               thread_name_prefix="health")
        # 内置下载器（v2.0）：懒加载——第一次真正发起下载/打开下载管理时才创建
        # 下载线程（会建 libtorrent session + DHT bootstrap），避免仅仅打开
        # 主窗口就产生额外的后台网络活动，与"启动爬虫"按钮的按需启动同一风格
        self._downloader: downloader.DownloadWorker | None = None
        self._download_stop = threading.Event()

        self._build_ui()
        self._restore_state()
        self.theme_btn.setText("🌙 深色" if bool(self.cfg.get("dark_theme", True)) else "☀️ 浅色")
        self.crawler_stopped.connect(self._on_crawler_stopped)
        self.search_done.connect(self._on_search_done)
        self.more_done.connect(self._on_more_done)
        self.thumb_ready.connect(self._on_thumb_ready)
        self.health_done.connect(self._on_health_done)
        self.status_done.connect(
            lambda ok, msg: self.status.setText(("✅ " if ok else "⚠ ") + msg))
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh_stats)
        self._timer.start(CRAWL_INTERVAL_MS)
        self._refresh_completer()
        self.do_search()
        # 启动即自动检测源连通性（可在设置里关闭）
        if self.cfg.get("health_check_on_startup", True):
            QTimer.singleShot(600, self.run_health_check)

    # ---------- UI 构建 ----------

    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)

        bar = QHBoxLayout()
        self.qedit = QLineEdit(placeholderText="输入关键词，广泛挖掘磁力 / 字幕 / 网页…")
        self.qedit.returnPressed.connect(self.do_search)
        # v3 阶段1：资源类型切换（默认"全部"= 旧行为，字幕走统一 ResourceSource）
        self.kind_box = QComboBox()
        self.kind_box.setToolTip("选择要挖掘的资源类型")
        for label, key in (("🌐 全部", "all"), ("🧲 磁力", "magnet"),
                           ("📄 字幕", "subtitle")):
            self.kind_box.addItem(label, key)
        self.kind_box.setFixedWidth(90)
        hist_btn = QToolButton()
        hist_btn.setText("🕐 历史")
        hist_btn.setToolTip("搜索记录：点击任一条直接重新搜索")
        hist_btn.setPopupMode(QToolButton.InstantPopup)
        self.hist_menu = QMenu(hist_btn)
        self.hist_menu.aboutToShow.connect(self._build_history_menu)
        hist_btn.setMenu(self.hist_menu)
        self.source_box = QComboBox()
        self.source_box.addItem("🌐 全部源", sources.ALL)
        self.source_box.addItem("💻 本地索引", sources.LOCAL)
        self.source_box.addItem("⭐ 收藏夹", FAV_KEY)
        for s in sources.SOURCES:
            self.source_box.addItem(f"🔗 {s.name}", s.id)
        self.type_box = QComboBox()
        self.type_box.addItem("全部类型", None)
        for t in TYPE_FILTERS:
            self.type_box.addItem({"video": "视频", "audio": "音频", "doc": "文档",
                                   "software": "软件", "archive": "压缩包"}[t], t)
        self.order_box = QComboBox()
        for label, key in (("最新发现", "time"), ("热度最高", "seeders"),
                           ("体积最大", "size"), ("名称", "name"),
                           ("⭐ 可信度优先", "score")):
            self.order_box.addItem(label, key)
        self.order_box.currentIndexChanged.connect(self._on_reorder)

        # ⚡ Ultra 饱和搜索入口（大小/时间/数量在弹出的面板中选择）
        self.ultra_btn = QPushButton("⚡ Ultra 饱和搜索")
        self.ultra_btn.setToolTip("全域饱和式搜索：并发全部源并自动深翻分页站点。\n"
                                  "点击后选择大小/时间/结果数量，再开始搜索")
        self.ultra_btn.clicked.connect(self.open_ultra)
        btn = QPushButton("搜索")
        btn.setObjectName("primaryBtn")
        btn.clicked.connect(self.do_search)
        bar.addWidget(self.qedit, 1)
        bar.addWidget(self.kind_box)
        bar.addWidget(hist_btn)
        bar.addWidget(self.source_box)
        bar.addWidget(self.type_box)
        bar.addWidget(self.order_box)
        bar.addWidget(btn)
        root.addLayout(bar)

        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 420)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.doubleClicked.connect(lambda _: self._copy_selected())
        self.table.selectionModel().currentRowChanged.connect(self._on_row_selected)

        splitter = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        # 结果内筛选：在已搜到的结果里即时过滤（空格分隔=全部包含），不重新联网
        self.filter_edit = QLineEdit(placeholderText="🔍 在结果中筛选（如 1080p 中字 -cam）… Ctrl+L")
        self.filter_edit.setClearButtonEnabled(True)
        # K-7：输入防抖——逐字触发 _render_merged() 在结果较多/勾选合并同名时
        # 会对全部结果重算一次 group_key() 正则替换，停止输入 200ms 后再渲染一次
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(200)
        self._filter_timer.timeout.connect(self._render_merged)
        self.filter_edit.textChanged.connect(lambda _: self._filter_timer.start())
        frow = QHBoxLayout()
        frow.addWidget(self.filter_edit, 1)
        self.group_cb = QCheckBox("合并同名资源")
        self.group_cb.setToolTip("同一片名在多个源/多个版本只显示做种最多的一条，名称后标注 [+N 版本]")
        self.group_cb.toggled.connect(lambda _: self._render_merged())
        frow.addWidget(self.group_cb)
        lv.addLayout(frow)
        lv.addWidget(self.table)
        splitter.addWidget(left)
        splitter.addWidget(self._build_preview())
        splitter.setStretchFactor(0, 8)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

        bot = QHBoxLayout()
        self.crawl_btn = QPushButton("启动爬虫")
        self.crawl_btn.clicked.connect(self.toggle_crawler)
        imp = QPushButton("导入磁力文件…")
        imp.clicked.connect(self.import_file)
        exp = QPushButton("导出当前结果…")
        exp.clicked.connect(self.export_results)
        self.theme_btn = QPushButton("🌙 深色")
        self.theme_btn.setFixedWidth(88)
        self.theme_btn.setToolTip("切换深色（夜网）/ 浅色（昼网）主题")
        self.theme_btn.clicked.connect(self._toggle_theme)
        javdb_btn = QPushButton("JavDB")
        javdb_btn.setToolTip("番号搜索（需在设置里配置网络代理）")
        javdb_btn.clicked.connect(self.open_javdb)
        ed2k_btn = QPushButton("🔗 eD2K")
        ed2k_btn.setToolTip("搜索 eDonkey 网络的 ed2k 链接（直连服务器，无需代理）")
        ed2k_btn.clicked.connect(self.open_ed2k)
        subs_btn = QPushButton("字幕搜索")
        subs_btn.setToolTip("按选中结果的片名搜索字幕（SubHD / 射手网 / SubtitleCat）")
        subs_btn.clicked.connect(self.open_subs)
        self.show_all_btn = QPushButton("显示全部结果")
        self.show_all_btn.setToolTip("解除大小/时间过滤与数量上限，显示本次搜索抓到的全部结果")
        self.show_all_btn.clicked.connect(self.show_all_results)
        self.more_btn = QPushButton("继续搜索")
        self.more_btn.setEnabled(False)
        self.more_btn.clicked.connect(self.continue_search)
        setting = QPushButton("设置")
        setting.clicked.connect(self.open_settings)
        self.download_mgr_btn = QPushButton("⬇ 下载管理")
        self.download_mgr_btn.setToolTip(
            "查看/管理内置下载器（磁力/BT）的任务队列：进度、速度、暂停/继续/删除")
        self.download_mgr_btn.clicked.connect(self.open_downloads)
        # 低频工具收进一个菜单，底栏只留高频操作，避免 11 个按钮挤成一排
        tools_btn = QToolButton()
        tools_btn.setText("🧰 工具")
        tools_btn.setPopupMode(QToolButton.InstantPopup)
        tools_menu = QMenu(tools_btn)
        for label, fn in (("JavDB 番号搜索", self.open_javdb),
                          ("🔗 eD2K 搜索", self.open_ed2k),
                          ("字幕搜索（按选中片名）", self.open_subs),
                          ("👁 监控任务…", self.open_watch),
                          ("📖 网页阅读器…", self.open_reader),
                          ("🕐 搜索时间线…", self.open_timeline),
                          ("📚 资源库规则…", self.open_rules),
                          ("🕸 关联图谱…", self.open_graph),
                          ("🤖 AI 摘要…", self.ai_summarize),
                          ("📄 导出报告…", self.export_report),
                          (None, None),
                          ("导入磁力文件…", self.import_file),
                          ("导出当前结果…  Ctrl+E", self.export_results)):
            if label is None:
                tools_menu.addSeparator()
            else:
                tools_menu.addAction(label).triggered.connect(lambda _=False, f=fn: f())
        tools_btn.setMenu(tools_menu)
        for w in (self.more_btn, self.show_all_btn, self.ultra_btn, tools_btn,
                  self.download_mgr_btn, self.crawl_btn, setting, self.theme_btn):
            bot.addWidget(w)
        bot.addStretch(1)
        root.addLayout(bot)

        # 搜索进度条（搜索/饱和期间显示）
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress.setFixedHeight(18)
        root.addWidget(self.progress)

        root.addLayout(self._build_health_row())   # 源状态栏（常驻底部）
        self.setCentralWidget(central)

        self.status = QLabel("就绪")
        self.statusBar().addWidget(self.status, 1)
        self._install_shortcuts()
        self.crawl_status = QLabel("爬虫未运行")
        self.statusBar().addPermanentWidget(self.crawl_status)

    # ---------- 预览面板 ----------

    def _build_preview(self) -> QWidget:
        panel = QWidget()
        v = QVBoxLayout(panel)
        v.setContentsMargins(6, 0, 0, 0)
        self.prev_img = QLabel("选中结果后\n加载预览图")
        self.prev_img.setObjectName("prev_img")
        self.prev_img.setAlignment(Qt.AlignCenter)
        self.prev_img.setMinimumSize(240, 250)
        self.prev_name = QLabel("")
        self.prev_name.setWordWrap(True)
        self.prev_meta = QLabel("")
        self.prev_meta.setWordWrap(True)
        btn = QPushButton("📋 复制磁力链接")
        btn.clicked.connect(self._copy_selected)
        open_btn = QPushButton("⬇ 用下载工具打开")
        open_btn.setObjectName("primaryBtn")
        open_btn.setToolTip("交给系统默认的 BT 客户端（qBittorrent/迅雷等）直接下载  Enter")
        open_btn.clicked.connect(self._open_selected)
        builtin_dl_btn = QPushButton("⬇ 用内置下载器下载")
        builtin_dl_btn.setToolTip(
            "加入本软件内置的下载队列（基于 libtorrent），与「用下载工具打开」并存，\n"
            "进度可在「⬇ 下载管理」里查看")
        builtin_dl_btn.clicked.connect(self._download_builtin_selected)
        fav_btn = QPushButton("☆ 收藏 / 取消")
        fav_btn.clicked.connect(self._toggle_fav_selected)
        v.addWidget(self.prev_img)
        v.addWidget(self.prev_name)
        v.addWidget(self.prev_meta)
        self.prev_files = QLabel("")
        self.prev_files.setWordWrap(True)
        self.prev_files.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.prev_files)
        v.addWidget(open_btn)
        v.addWidget(builtin_dl_btn)
        v.addWidget(btn)
        v.addWidget(fav_btn)
        v.addStretch(1)
        return panel

    def _on_row_selected(self, cur: QModelIndex, _prev=None) -> None:
        row = cur.row()
        if not (0 <= row < len(self.model.rows)):
            return
        r = self.model.rows[row]
        self._prev_token += 1
        token = self._prev_token
        name = r.get("name") or ""
        self.prev_name.setText(name or "（未知名称）")
        size = r.get("total_size") or 0
        sd = r.get("seeders")
        self.prev_meta.setText(" | ".join([
            f"大小: {_human(size)}" if size else "大小: —",
            f"来源: {r.get('source') or '—'}",
            f"做种: {'?' if sd is None else sd}",
            f"类型: {r.get('ext') or '—'}",          # UI-4：与结果表格列展示维度对齐
            f"发现时间: {time_str(r.get('discovered_at')) or '—'}",
        ]))
        self.prev_files.setText(self._files_text(r.get("infohash") or ""))
        self.prev_img.setPixmap(QPixmap())
        if not name:
            self.prev_img.setText("无预览图")
            return
        self.prev_img.setText("加载预览图…")
        self._pool.submit(self._load_thumb, token, name, r.get("infohash"))

    def _load_thumb(self, token: int, name: str, infohash: str | None) -> None:
        try:
            path = thumbs.get_thumb(name, infohash=infohash)
        except Exception:
            path = None
        self.thumb_ready.emit(token, path or "")

    def _on_thumb_ready(self, token: int, path: str) -> None:
        if token != self._prev_token or not path:
            if token == self._prev_token:
                self.prev_img.setText("未找到预览图")
            return
        pm = QPixmap(path)
        if pm.isNull():
            self.prev_img.setText("未找到预览图")
            return
        self.prev_img.setText("")
        self.prev_img.setPixmap(pm.scaled(
            self.prev_img.width() or 260, 250,
            Qt.KeepAspectRatio, Qt.SmoothTransformation))

    # ---------- 搜索与结果操作 ----------

    def do_search(self) -> None:
        # v3 阶段1：资源类型切换——字幕走已有的完整字幕对话框（零回归），
        # 主表仍专注磁力；统一 ResourceSource 基础设施已就位，后续阶段再逐步
        # 把非磁力结果接入同一结果区。
        kind = self.kind_box.currentData() if hasattr(self, "kind_box") else "all"
        if kind == "subtitle":
            sel = self._selected()
            seed = sel[0].get("name") if sel else ""
            self.open_subs(seed_query=seed)
            return
        q = self.qedit.text().strip()
        # v3 P0：布尔语法——仅当输入含 AND/OR/NOT/"短语" 时启用，
        # 普通查询完全沿用旧逻辑（零回归）
        try:
            from ..query import parse_query
            pq = parse_query(q)
            if not pq.is_empty and (pq.any_terms or any(
                    t.upper() in ("AND", "OR", "NOT") for t in __import__("re").findall(r"\S+", q))):
                q = pq.source_query or q
        except Exception:
            pass
        if q:
            self.storage.add_history(q)
        token = self._search_token = self._search_token + 1
        self._merged = []
        self._seen = set()
        self._done = 0
        self._failed = []
        self._unreachable = []
        # 新一轮搜索作废在途的"继续搜索"回调，否则计数器永不归零，
        # 继续按钮会因 token 不匹配而永久卡死
        self._more_busy = 0
        self.model.update_rows([])

        key = self.source_box.currentData() or sources.ALL
        t = self.type_box.currentData()
        order = self.order_box.currentData() or "time"

        if key == FAV_KEY:
            for r in self.storage.favorites():
                self._add_merged(dict(r))
            self._pending = 0
            self.more_btn.setEnabled(False)
            self._ultra_active = False
            self._render_merged()
            self.status.setText(f"⭐ 收藏夹 共 {len(self._merged)} 条（可用上方筛选框过滤）")
            return

        if key in (sources.ALL, sources.LOCAL):
            # C：把本地库里同词的历史结果也纳入结果池一起排序——
            # 用更大的检索上限（至少 2000），避免历史结果在合并前就被
            # storage.search 的 LIMIT 砍掉；最终展示仍受 _result_limit 控制。
            rows, _ = self.storage.search(q, types=[t] if t else None,
                                          order=order,
                                          limit=max(self._result_limit, 2000))
            for r in rows:
                self._add_merged(dict(r))
            self._render_merged()

        web = sources.select(self.cfg, key) if q else []
        self._pending = len(web)
        # S-2：统计因未配代理而被排除出"全部源"默认聚合的源——零探测成本，
        # 只是把已知的静态事实（哪些源需要代理）在搜索后的状态栏讲清楚。
        # 注意：如果启动时自动探测到了本机代理，这些源实际上是参与搜索的，
        # 就不该再提示"未参与"。
        proxy_cfg = (self.cfg.get("proxy") or "").strip()
        auto_proxy = sources.RUNTIME.get("auto_proxy", "")
        self._proxy_excluded = (
            [s.name for s in sources.SOURCES
             if key == sources.ALL and not proxy_cfg and not auto_proxy
             and sources.is_enabled(s, self.cfg)
             and getattr(s, "need_proxy", False)]
            if q else []
        )
        # ⚡ Ultra 饱和搜索：首轮完成后自动深翻分页源（见 _ultra_continue）
        self._ultra_active = (self._pending_ultra
                              and key != sources.LOCAL and bool(web))
        self._pending_ultra = False
        self._ultra_last = None
        for s in web:
            self._pool.submit(self._web_search, token, s, q)
        # 翻页/扩展型源的"继续搜索"剩余轮次与下一页页码
        self._more_rounds = {s.id: getattr(s, "more_rounds", 0) for s in web
                             if getattr(s, "supports_more", False)}
        self._more_page = {s.id: getattr(s, "initial_pages", 1) + 1 for s in web
                           if getattr(s, "supports_more", False)}
        self._more_added = 0
        self._auto_extra_done = False   # A: 首轮完成后自动补抓一轮翻页源的结果
        self.more_btn.setEnabled(
            any(v > 0 for v in self._more_rounds.values()) and bool(q))
        self._update_status()

    def _add_merged(self, r: dict) -> bool:
        ih = (r.get("infohash") or "").lower()
        if len(ih) != 40 or ih in self._seen:
            return False
        self._seen.add(ih)
        r["infohash"] = ih
        r.setdefault("seeders", None)
        r.setdefault("discovered_at", r.get("added") or int(time.time()))
        r.setdefault("source", "web")
        self._merged.append(r)
        return True

    def _budget_for(self, src, timeout: float | None = None) -> float:
        """单源硬超时（秒）：默认 web_timeout + 10；源可声明 search_budget 覆盖。

        两段式抓详情的源（heimabo/0cili）天然慢，给固定的默认值会在并发搜索时
        被提前放弃，结果整源丢失——这类源自己声明更大的预算。
        """
        t = float(self.cfg.get("web_timeout", 12)) if timeout is None else float(timeout)
        own = float(getattr(src, "search_budget", 0.0) or 0.0)
        return own if own > 0 else t + SRC_HARD_GRACE

    def _web_search(self, token: int, src, query: str) -> None:
        """工作线程：单源检索；任何异常只算该源失败，不牵连其它源。"""
        if time.monotonic() < self._src_cooldown.get(src.id, 0.0):
            self.search_done.emit(token, src.id, [], "")  # 冷却中，直接跳过
            return
        t0 = time.monotonic()
        timeout = float(self.cfg.get("web_timeout", 12))
        net_err_holder: dict = {}
        # 自动代理：need_proxy 源在自己线程里注入探测到的代理，直连源不注入
        if getattr(src, "need_proxy", False) and not (self.cfg.get("proxy") or "").strip():
            _set_thread_auto_proxy(sources.RUNTIME.get("auto_proxy", ""))
        try:
            results = _call_bounded(lambda: src.search(query, timeout=timeout),
                                    self._budget_for(src, timeout), net_err_holder)
            self._src_cooldown.pop(src.id, None)
            net_err = net_err_holder.get("net_err", False)
            if net_err:
                # S-1：源内部 try/except 把连接失败/超时吞成了 []，但确实命中过
                # 网络层异常——不是关键词真的没有结果，进冷却避免反复白等
                self._src_cooldown[src.id] = time.monotonic() + SRC_COOLDOWN_SEC
            elif not results and time.monotonic() - t0 >= timeout:
                # 耗尽整个超时预算仍 0 结果：多半是死站/被墙，进冷却
                self._src_cooldown[src.id] = time.monotonic() + SRC_COOLDOWN_SEC
            self.search_done.emit(token, src.id, results,  # B: 不再截到 100 条
                                  _NET_UNREACHABLE_MARK if net_err else "")
        except Exception as e:
            self._src_cooldown[src.id] = time.monotonic() + SRC_COOLDOWN_SEC
            prefix = _NET_UNREACHABLE_MARK if net_err_holder.get("net_err") else ""
            self.search_done.emit(token, src.id, [], f"{prefix}{type(e).__name__}: {e}")

    def _on_search_done(self, token: int, src_id: str, results: list, err: str) -> None:
        if token != self._search_token:
            return  # 过期的搜索轮次，丢弃
        self._done += 1
        if err.startswith(_NET_UNREACHABLE_MARK):
            # S-1：哪怕源自己把网络层异常吞成了 []、没有向上抛异常，这里也要
            # 单独记一笔，不要和"真正抛异常/硬超时"的 _failed 混在一起
            self._unreachable.append(src_id)
            err = err[len(_NET_UNREACHABLE_MARK):]
        if err:
            self._failed.append(src_id)
        fresh = [r for r in results if self._add_merged(r)]
        if fresh:
            try:
                self.storage.upsert_web(fresh)  # 入库，本地源之后也能搜到
            except Exception as e:
                log.warning("搜索结果入库失败（%s 条）: %s", len(fresh), e)
        self._sort_merged()
        self._render_merged()
        self._update_status()
        self._update_progress()
        if self._ultra_active and self._done >= self._pending:
            QTimer.singleShot(300, self._ultra_continue)
        elif (not getattr(self, "_auto_extra_done", True)
              and self._done >= self._pending and self._pending
              and any(v > 0 for v in self._more_rounds.values())):
            # A：首轮全部返回后自动补抓一轮翻页源（csv/bitsearch/heimabo 等），
            # 只补一轮，不无限循环；用户仍可继续点「继续搜索」深挖。
            self._auto_extra_done = True
            self.status.setText(f"首轮 {len(self._merged)} 条，自动补抓更多结果…")
            QTimer.singleShot(200, lambda: self._auto_extra_round(token))

    def _auto_extra_round(self, token: int) -> None:
        """首轮完成后自动触发一轮翻页（复用 continue_search 的源选择逻辑）。"""
        if token != self._search_token:
            return  # 用户已经发起了新搜索，放弃这次自动补抓
        self.continue_search()

    def _on_reorder(self) -> None:
        if self._merged:
            self._sort_merged()
            self._render_merged()

    def _update_progress(self) -> None:
        """进度条：Ultra=百分比（已获取/上限）；其余阶段=脉冲。"""
        if self._ultra_active:
            self.progress.setVisible(True)
            cap = max(1, self._result_limit)
            self.progress.setRange(0, cap)
            matched = len(self._filtered_view(self._merged))
            self.progress.setValue(min(matched, cap))
            self.progress.setTextVisible(True)
            self.progress.setFormat(f"⚡ 饱和搜索 %p%（符合条件 %v / 目标 {cap} 条）")
        elif self._more_busy:
            self.progress.setVisible(True)
            self.progress.setRange(0, 0)
            self.progress.setTextVisible(False)
            self.progress.setFormat("继续搜索中…")
        elif self._pending and self._done < self._pending:
            self.progress.setVisible(True)
            self.progress.setRange(0, 0)
            self.progress.setTextVisible(False)
            self.progress.setFormat("首轮搜索中…")
        else:
            self.progress.setVisible(False)

    # ---------- 显示全部结果 ----------

    def show_all_results(self) -> None:
        """解除大小/时间过滤与数量上限，显示本次搜索抓到的全部结果。"""
        if not self._merged:
            self.status.setText("当前没有可显示的结果，请先搜索")
            return
        self._size_filter = (0, None)
        self._time_filter = 0
        n = len(self._merged)
        sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        self.model.update_rows(list(self._merged))
        self.table.setSortingEnabled(sorting)
        self.status.setText(f"已显示全部 {n} 条结果（过滤与上限已解除）")

    # ---------- 搜索记录 ----------

    def _check_watches(self) -> None:
        """v3 P0：轮询监控关键词，发现上次通知后的新结果则提示。"""
        try:
            watches = self.storage.get_watches()
            if not watches:
                return
            total_hits = 0
            for w in watches:
                rows, _ = self.storage.search(w["keyword"], limit=20)
                fresh = [r for r in rows
                         if (r.get("discovered_at") or 0) > (w["last_notified_at"] or 0)]
                if fresh:
                    self.storage.mark_watch_notified(w["keyword"], len(fresh))
                    total_hits += len(fresh)
            if total_hits:
                self.status.setText(f"👁 监控命中 {total_hits} 条新资源（工具菜单 → 监控任务）")
        except Exception as e:
            log.warning("监控轮询失败: %s", e)

    def _refresh_completer(self) -> None:
        """搜索框输入联想：来自历史记录（包含式匹配）。"""
        from PySide6.QtWidgets import QCompleter
        words = [r["query"] for r in self.storage.get_history(50)]
        completer = QCompleter(words, self.qedit)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        self.qedit.setCompleter(completer)

    def _build_history_menu(self) -> None:
        """搜索记录下拉：最近 20 条，点击即重新搜索；附清空入口。"""
        self.hist_menu.clear()
        hist = self.storage.get_history(20)
        if not hist:
            empty = self.hist_menu.addAction("（暂无搜索记录）")
            empty.setEnabled(False)
        for r in hist:
            q = r["query"]
            act = self.hist_menu.addAction(f"🕐 {q[:40]}")
            act.setToolTip(f"搜索于 {time_str(r['ts'])}")
            act.triggered.connect(lambda _=False, qq=q: self._search_from_history(qq))
        self.hist_menu.addSeparator()
        a_clear = self.hist_menu.addAction("🗑 清空搜索记录")
        a_clear.triggered.connect(self._clear_history)

    def _search_from_history(self, q: str) -> None:
        self.qedit.setText(q)
        self.do_search()

    def _clear_history(self) -> None:
        self.storage.clear_history()
        self._refresh_completer()
        self.status.setText("搜索记录已清空")

    # ---------- 过滤视图与 Ultra 饱和搜索 ----------

    def _filtered_view(self, rows) -> list:
        """按大小/时间过滤结果；仅勾选“只显示符合条件”时生效。

        Ultra 饱和搜索默认解除限制（显示全部），避免大量结果被藏起来。
        """
        lo, hi = self._size_filter
        secs = self._time_filter
        gb = 1024 ** 3
        now = time.time()
        out = []
        for r in rows:
            size = r.get("total_size") or 0
            if size < lo * gb:
                continue
            if hi is not None and size >= hi * gb:
                continue
            if secs:
                ts = r.get("added") or r.get("discovered_at") or 0
                if not ts or now - ts > secs:
                    continue
            out.append(r)
        return out

    def _render_merged(self) -> None:
        """过滤 + 截取上限后渲染结果表。

        更新期间临时关闭表格排序：setSortingEnabled 下每次 reset 都会
        触发视图重排序并与 reset 嵌套，曾出现"模型有行、表格空白"。
        """
        view = self._text_filter(self._filtered_view(self._merged))
        if getattr(self, "group_cb", None) is not None and self.group_cb.isChecked():
            view = group_rows(view)
        view = view[:self._result_limit]
        sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        self.model.update_rows(view)
        self.table.setSortingEnabled(sorting)

    def _files_text(self, infohash: str) -> str:
        try:
            files = self.storage.files(infohash, 30)
        except Exception:
            files = []
        if not files:
            return "<span style='color:#8e8e99'>文件列表：暂无（网络源结果不含文件清单）</span>"
        lines = [f"{p.split('/')[-1][:48]} — {_human(s)}" for p, s in files[:12]]
        more = f"<br>… 共 {len(files)}+ 个文件" if len(files) > 12 else ""
        return "<b>文件列表</b><br>" + "<br>".join(
            l.replace("<", "&lt;") for l in lines) + more

    def _text_filter(self, rows) -> list:
        """结果内筛选：空格分隔=全部包含；前缀 - 表示排除。不区分大小写。"""
        fe = getattr(self, "filter_edit", None)
        text = fe.text().strip().lower() if fe else ""
        if not text:
            return rows
        inc = [t for t in text.split() if not t.startswith("-")]
        exc = [t[1:] for t in text.split() if t.startswith("-") and len(t) > 1]
        out = []
        for r in rows:
            n = (r.get("name") or "").lower()
            if all(t in n for t in inc) and not any(t in n for t in exc):
                out.append(r)
        return out

    def _ultra_continue(self) -> None:
        """Ultra 饱和搜索主循环：自动深翻分页源直到上限/饱和/轮次尽。"""
        if not self._ultra_active:
            return
        cap = self._result_limit
        if len(self._filtered_view(self._merged)) >= cap:
            return self._ultra_finish(f"⚡ Ultra 完成：已达上限 {cap} 条")
        if self._ultra_last == 0:
            return self._ultra_finish(
                f"⚡ Ultra 完成：全域已饱和，无更多新结果（共 {len(self._merged)} 条）")
        if not any(v > 0 for v in self._more_rounds.values()):
            # 饱和式：给支持分页的源续轮次，继续深挖
            for s in sources.SOURCES:
                if getattr(s, "supports_more", False):
                    self._more_rounds[s.id] = self._more_rounds.get(s.id, 0) + 5
            if not any(v > 0 for v in self._more_rounds.values()):
                return self._ultra_finish("⚡ Ultra 完成：没有可翻页的源")
        self.status.setText(f"⚡ Ultra 饱和搜索中… 已获取 {len(self._merged)} 条")
        self.continue_search()

    def _ultra_finish(self, msg: str) -> None:
        self._ultra_active = False
        self.progress.setValue(self.progress.maximum())   # 收尾拉满
        self._render_merged()                             # 最终渲染兜底
        self.status.setText(msg)
        self.more_btn.setEnabled(
            any(v > 0 for v in self._more_rounds.values())
            and bool(self.qedit.text().strip()))

    def _sort_merged(self) -> None:
        order = self.order_box.currentData() or "time"
        if order == "size":
            self._merged.sort(key=lambda r: r.get("total_size") or 0, reverse=True)
        elif order == "name":
            self._merged.sort(key=lambda r: (r.get("name") or "").lower())
        elif order == "seeders":
            self._merged.sort(key=lambda r: r.get("seeders") if r.get("seeders") is not None else -1,
                              reverse=True)
        elif order == "score":
            from ..scoring import score_result
            now = time.time()
            self._merged.sort(key=lambda r: score_result(r, now), reverse=True)
        else:
            self._merged.sort(key=lambda r: r.get("discovered_at") or 0, reverse=True)

    def _update_status(self) -> None:
        if self._pending and self._done < self._pending:
            head = f"网络搜索中 源 {self._done}/{self._pending}"
        elif self._pending:
            head = f"搜索完成 源 {self._done}/{self._pending}"
        else:
            head = "本地索引"
        if self._failed:
            head += "（失败: " + ", ".join(f[:26] for f in self._failed[:3]) + "）"
        if self._unreachable:
            # S-1：区分"源内部吞掉的网络层异常"与真正的 0 结果
            uniq = sorted(set(self._unreachable))
            head += (f"（{len(uniq)} 个源因网络不可达未搜到：" +
                     "、".join(uniq[:3]) + "）")
        elif self._proxy_excluded:
            # S-2：未配代理时的静态提示（零探测成本）
            head += (f"（未配代理，{len(self._proxy_excluded)} 个源未参与：" +
                     "、".join(self._proxy_excluded[:3]) + "，可在设置里配置代理）")
        self.status.setText(f"{head} | 共 {len(self._merged)} 条")
        self._update_progress()

    # ---------- 继续搜索 ----------

    def continue_search(self) -> None:
        q = self.qedit.text().strip()
        if not q:
            self.status.setText("先输入关键词搜索，再用「继续搜索」翻页")
            return
        if self._more_busy:
            return
        key = self.source_box.currentData() or sources.ALL
        page_srcs = []
        for s in sources.SOURCES:
            if not getattr(s, "supports_more", False):
                continue
            if key not in (sources.ALL, s.id):
                continue
            if self._more_rounds.get(s.id, 0) <= 0:
                continue
            page_srcs.append(s)
        if not page_srcs:
            exhausted = [s.name for s in sources.SOURCES
                         if self._more_rounds.get(s.id, 0) <= 0
                         and getattr(s, "supports_more", False)]
            if exhausted:
                self.status.setText(
                    f"已翻到底：{'、'.join(exhausted)} 没有更多结果了")
            else:
                capable = [s.name for s in sources.SOURCES
                           if getattr(s, "more_rounds", 0) > 0]
                self.status.setText(
                    "当前所选源不支持翻页"
                    + (f"（可翻页：{'、'.join(capable)}）" if capable else ""))
            self.more_btn.setEnabled(False)
            return
        token = self._search_token
        self._more_busy = len(page_srcs)
        self._more_added = 0
        self.more_btn.setEnabled(False)
        self.status.setText("继续搜索中…")
        for s in page_srcs:
            self._more_rounds[s.id] -= 1
            page = self._more_page.get(s.id, getattr(s, "initial_pages", 1) + 1)
            self._more_page[s.id] = page + 1
            self._pool.submit(self._search_more_task, token, s, q, page)

    def _search_more_task(self, token: int, src, q: str, page: int = 1) -> None:
        if time.monotonic() < self._src_cooldown.get(src.id, 0.0):
            self.more_done.emit(token, src.id, [], "")  # 冷却中，直接跳过
            return
        if getattr(src, "need_proxy", False) and not (self.cfg.get("proxy") or "").strip():
            _set_thread_auto_proxy(sources.RUNTIME.get("auto_proxy", ""))
        try:
            timeout = float(self.cfg.get("web_timeout", 12))
            results = _call_bounded(
                lambda: src.search_more(q, page, timeout=timeout),
                self._budget_for(src, timeout))
            self._src_cooldown.pop(src.id, None)
            self.more_done.emit(token, src.id, results, "")  # B: 不截断
        except Exception as e:
            self._src_cooldown[src.id] = time.monotonic() + SRC_COOLDOWN_SEC
            self.more_done.emit(token, src.id, [], f"{type(e).__name__}: {e}")

    def _on_more_done(self, token: int, src_id: str, results: list, err: str) -> None:
        if token != self._search_token:
            return
        self._more_busy = max(0, self._more_busy - 1)
        fresh = [r for r in results if self._add_merged(r)]
        if fresh:
            try:
                self.storage.upsert_web(fresh)
            except Exception as e:
                log.warning("继续搜索结果入库失败（%s 条）: %s", len(fresh), e)
        self._more_added += len(fresh)
        self._sort_merged()
        self._render_merged()
        self._update_progress()
        if self._more_busy == 0:
            self._ultra_last = self._more_added
            if self._ultra_active:
                self.status.setText(
                    f"⚡ Ultra 饱和搜索中… 已获取 {len(self._merged)} 条")
                QTimer.singleShot(400, self._ultra_continue)
                return
            if not self._more_added and err:
                self.status.setText(f"继续搜索：该轮无更多结果（{err[:40]}）")
            elif not self._more_added:
                self.status.setText("继续搜索：没有更多结果了")
            else:
                self.status.setText(f"继续搜索 +{self._more_added} 条 | 共 {len(self._merged)} 条")
            has_rounds = any(v > 0 for v in self._more_rounds.values())
            self.more_btn.setEnabled(has_rounds and bool(self.qedit.text().strip()))

    # ---------- Ultra 饱和搜索 ----------

    def open_ultra(self) -> None:
        """打开全量饱和搜索面板（独立搜索框 + 大小/时间/数量）。"""
        dlg = UltraDialog(self.qedit.text().strip(), self._size_filter,
                          self._time_filter, self._result_limit, self)
        if dlg.exec() != QDialog.Accepted:
            return
        q = dlg.keyword()
        if not q:
            self.status.setText("饱和搜索框为空，未启动")
            return
        self.qedit.setText(q)            # 主搜索框同步（复制/导出等沿用）
        self._size_filter = dlg.size_range()
        self._time_filter = dlg.time_secs()
        self._result_limit = dlg.limit()
        self._pending_ultra = True
        self.status.setText(f"⚡ 全量饱和搜索启动：{q[:24]} | "
                            f"{dlg.size_box.currentText()} | {dlg.time_box.currentText()}")
        self.do_search()

    # ---------- 字幕搜索 ----------

    def open_javdb(self) -> None:
        JavdbWindow(self.qedit.text().strip(), self).exec()

    def open_ed2k(self) -> None:
        Ed2kWindow(self).exec()

    def open_subs(self, seed_query: str = "") -> None:
        q = self.qedit.text().strip()
        if seed_query:
            cleaned = thumbs.clean_title(seed_query)
            q = cleaned if len(cleaned) >= 3 else q
        elif not q:
            sel = self._selected()
            if sel and sel[0].get("name"):
                cleaned = thumbs.clean_title(sel[0]["name"])
                q = cleaned if len(cleaned) >= 3 else q
        SubsDialog(q, self).exec()

    def open_watch(self) -> None:
        """v3 P0：打开监控任务管理对话框。"""
        from .watch_dialog import WatchDialog
        WatchDialog(self.storage, self).exec()

    def open_reader(self) -> None:
        """v3 阶段4：打开网页阅读器；若选中结果带 detail/url 则预填。"""
        from .reader_dialog import ReaderDialog
        seed = ""
        sel = self._selected()
        if sel:
            seed = str(sel[0].get("detail") or sel[0].get("url") or "")
        ReaderDialog(self.storage, seed, self).exec()

    def open_timeline(self) -> None:
        """v3 阶段4：搜索历史时间线；双击某条回填搜索框。"""
        from .timeline_dialog import TimelineDialog
        dlg = TimelineDialog(self.storage, self)
        if dlg.exec() == QDialog.Accepted:
            q = getattr(dlg, "selected_query", "")
            if q:
                self.qedit.setText(q)
                self.do_search()

    def open_rules(self) -> None:
        """v3 阶段4：自定义源规则包管理（纯 JSON，重启后生效）。"""
        from .rules_dialog import RulesDialog
        RulesDialog(self).exec()

    def open_graph(self) -> None:
        """v3 阶段5：当前结果集的关联图谱。"""
        if not self.model.rows:
            self.status.setText("先搜索出一批结果，再打开关联图谱")
            return
        from .graph_dialog import GraphDialog
        GraphDialog(list(self.model.rows), self.qedit.text().strip(), self).exec()

    def ai_summarize(self) -> None:
        """v3 阶段5：对当前结果集做可选 AI 摘要（需在设置里配置端点）。"""
        from .. import ai_summary
        if not ai_summary.is_configured(self.cfg):
            self.status.setText("AI 摘要未启用：请在设置 → 界面与行为 里填写 AI 端点")
            return
        if not self.model.rows:
            self.status.setText("没有可摘要的结果")
            return
        names = "\n".join((r.get("name") or r.get("infohash", ""))
                          for r in self.model.rows[:40])
        self.status.setText("AI 摘要生成中…")
        self._pool.submit(self._ai_task, names)

    def _ai_task(self, text: str) -> None:
        from .. import ai_summary
        summary = ai_summary.summarize(text, self.cfg)
        self.status_done.emit(bool(summary),
                             summary or "AI 摘要失败或端点未响应（不影响其它功能）")

    def export_report(self) -> None:
        """v3 P0：导出当前结果为 Markdown 报告（含查询与来源信息）。"""
        if not self.model.rows:
            self.status.setText("没有可导出的结果")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "导出挖掘报告", "traceweave_report", "Markdown (*.md);;CSV (*.csv)")
        if not path:
            return
        from datetime import datetime
        lines = [
            f"# 蛛丝马迹 · 挖掘报告",
            f"",
            f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"- 查询词：`{self.qedit.text().strip() or '（本地索引）'}`",
            f"- 结果数：{len(self.model.rows)}",
            f"",
            f"| 名称 | 大小 | 来源 | 做种 | infohash |",
            f"|---|---|---|---|---|",
        ]
        for r in self.model.rows:
            name = (r.get("name") or "—").replace("|", "\\|")
            lines.append(f"| {name} | {_human(r.get('total_size') or 0)} | "
                         f"{r.get('source') or '—'} | "
                         f"{r.get('seeders') if r.get('seeders') is not None else '?'} | "
                         f"{r.get('infohash', '')[:16]}… |")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        self.status.setText(f"已导出报告 {len(self.model.rows)} 条 → {path}")

    def _check_scope(self, url: str) -> bool:
        """v3 P0：合规范围校验，拦截 .onion/内网地址并提示。"""
        from ..compliance import check_scope
        ok, reason = check_scope(url)
        if not ok:
            QMessageBox.warning(self, "超出工具范围", reason + "。蛛丝马迹仅检索公开互联网资源。")
        return ok

    # ---------- 浏览器打开 / 主题切换 ----------

    # ---------- 源状态栏（底部常驻） ----------

    _CHIP_COLORS = {
        "ok": "#2e9e4f",        # 绿：直连可通
        "proxy": "#d9a520",     # 黄：需代理
        "fail": "#c0392b",      # 红：不通
        "checking": "#8e8e99",  # 灰：检测中
        "unknown": "#8e8e99",
    }

    def _build_health_row(self):
        """底部源状态栏：每源一个色点按钮（点击直通网站）+ 重试。

        绿=直连通过、黄=需代理、红=不通；右键可批量打开/查看详情。
        """
        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 2)
        cap = QLabel("源状态 ♡")
        cap.setToolTip("绿=直连可用 · 黄=需代理 · 红=不通；点色点直接打开该网站")
        row.addWidget(cap)

        self.health_chips: dict[str, QPushButton] = {}
        self._health_detail: dict[str, str] = {}
        for s in sources.SOURCES:
            btn = QPushButton(f"● {s.name}")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(f"{s.name}：检测中…")
            btn.setStyleSheet(self._chip_qss("unknown"))
            btn.clicked.connect(lambda _=False, src=s: self._open_source(src))
            btn.setContextMenuPolicy(Qt.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda pos, src=s: self._health_context_menu(src, pos))
            self.health_chips[s.id] = btn
            row.addWidget(btn)

        self.health_retry = QPushButton("重试")
        self.health_retry.setFixedWidth(56)
        self.health_retry.setToolTip("重新检测所有源的连通性")
        self.health_retry.clicked.connect(self.run_health_check)
        row.addWidget(self.health_retry)
        row.addStretch(1)

        self.health_summary = QLabel("")
        row.addWidget(self.health_summary)
        return row

    def _chip_qss(self, state: str) -> str:
        c = self._CHIP_COLORS.get(state, self._CHIP_COLORS["unknown"])
        return (f"QPushButton {{ color: {c}; border: 1px solid {c}66;"
                f" border-radius: 9px; padding: 1px 8px; }}"
                f"QPushButton:hover {{ background: {c}22; }}")

    def run_health_check(self) -> None:
        """并发检测所有内置源（直连优先，失败再试代理）。"""
        self._health_token += 1
        token = self._health_token
        self.health_retry.setEnabled(False)
        for s in sources.SOURCES:
            self._set_chip(s.id, "checking", f"{s.name}：检测中…")
            self._health_pool.submit(self._health_task, token, s)
        self.health_summary.setText("检测中…")

    def _health_task(self, token: int, src) -> None:
        # D：AnimeGarden 等慢源实测 3.9s 且偶发超时，统一 5s 容易误判红；
        # 有 search_budget 声明的慢源给 12s，其余仍 5s 快速探测。
        slow = float(getattr(src, "search_budget", 0.0) or 0.0) > 0
        timeout = 12.0 if slow else 5.0
        proxy = (self.cfg.get("proxy") or "").strip()
        # 自动代理：已知 need_proxy 的源直接走代理探测，不白等直连超时
        prefer_proxy = bool(getattr(src, "need_proxy", False))
        if prefer_proxy and not proxy:
            proxy = sources.RUNTIME.get("auto_proxy", "")
        state, detail = health.check_source(
            src, proxy=proxy, timeout=timeout, prefer_proxy=prefer_proxy)
        self.health_done.emit(token, src.id, state, detail)

    def _set_chip(self, sid: str, state: str, tooltip: str) -> None:
        btn = self.health_chips.get(sid)
        if btn is None:
            return
        btn.setStyleSheet(self._chip_qss(state))
        btn.setToolTip(tooltip)
        self._health_detail[sid] = tooltip
        self._health_state[sid] = state

    def _on_health_done(self, token: int, sid: str, state: str, detail: str) -> None:
        if token != self._health_token:
            return
        self._set_chip(sid, state, f"{detail}\n（点击可在浏览器打开该网站）")
        # 状态计数以字典为准：色点颜色只是呈现，不能当数据源
        done = sum(1 for s in sources.SOURCES
                   if self._health_state.get(s.id, "checking") != "checking")
        if done >= len(sources.SOURCES):
            ok = sum(1 for s in sources.SOURCES
                     if self._health_state.get(s.id) == "ok")
            proxy = sum(1 for s in sources.SOURCES
                        if self._health_state.get(s.id) == "proxy")
            fail = len(sources.SOURCES) - ok - proxy
            self.health_summary.setText(
                f"直连 {ok} · 需代理 {proxy} · 不通 {fail}")
            self.health_retry.setEnabled(True)

    def _open_source(self, src) -> None:
        """点击色点：直通该网站（有关键词则直接搜该关键词）。"""
        q = self.qedit.text().strip()
        home = getattr(src, "site_url", "") or getattr(src, "probe_url", "")
        tpl = health.SEARCH_URLS.get(src.id, "")
        url = tpl.format(q=urllib.parse.quote(q)) if (q and tpl) else home
        if not url:
            return
        QDesktopServices.openUrl(QUrl(url))
        self.status.setText(f"已在浏览器打开 {src.name}"
                            + (f"（搜索「{q[:18]}」）" if q and tpl else ""))

    def _health_context_menu(self, src, pos) -> None:
        menu = QMenu(self)
        a_open = menu.addAction(f"打开 {src.name}")
        a_open_all = menu.addAction("打开全部「直连可用」的站点")
        menu.addSeparator()
        a_detail = menu.addAction("详细检测（含候选站点监控）…")
        chosen = menu.exec(self.health_chips[src.id].mapToGlobal(pos))
        if chosen is a_open:
            self._open_source(src)
        elif chosen is a_open_all:
            self._open_direct_ok_sites()
        elif chosen is a_detail:
            HealthDialog(self).exec()

    def _open_direct_ok_sites(self) -> None:
        """批量打开所有直连可用的站点（带当前关键词）。"""
        q = self.qedit.text().strip()
        opened = 0
        for s in sources.SOURCES:
            if self._health_state.get(s.id) != "ok":
                continue
            tpl = health.SEARCH_URLS.get(s.id, "")
            url = tpl.format(q=urllib.parse.quote(q)) if (q and tpl) else s.site_url
            if url:
                QDesktopServices.openUrl(QUrl(url))
                opened += 1
        self.status.setText(f"已打开 {opened} 个直连可用站点"
                            + (f"（搜索「{q[:16]}」）" if q else ""))

    def _toggle_theme(self) -> None:
        dark = not bool(self.cfg.get("dark_theme", True))
        self.cfg["dark_theme"] = dark
        config.save(self.cfg)
        theme.apply(QApplication.instance(), dark)
        self.theme_btn.setText("🌙 深色" if dark else "☀️ 浅色")
        self.status.setText("已切换" + ("夜网深色主题" if dark else "昼网浅色主题"))

    def _selected(self):
        idxs = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self.model.rows[i] for i in idxs]

    def _context_menu(self, pos) -> None:
        sel = self._selected()
        if not sel:
            return
        menu = QMenu(self)
        a_open = menu.addAction("⬇ 用下载工具打开")
        a_builtin_dl = menu.addAction("⬇ 用内置下载器下载")
        a_copy = menu.addAction("复制磁力链接")
        a_name = menu.addAction("复制名称")
        menu.addSeparator()
        a_fav = menu.addAction("加入收藏")
        a_unfav = menu.addAction("取消收藏")
        act = menu.exec(self.table.viewport().mapToGlobal(pos))
        if act == a_copy:
            self._copy_selected()
        elif act == a_name:
            names = "\n".join((r["name"] or "（未知名称）") for r in sel)
            QApplication.clipboard().setText(names)
            self.status.setText(f"已复制名称 ×{len(sel)}")
        elif act == a_open:
            self._open_selected()
        elif act == a_builtin_dl:
            self._download_builtin_selected()
        elif act == a_fav:
            self._set_fav(sel, True)
        elif act == a_unfav:
            self._set_fav(sel, False)

    def _set_fav(self, sel, on: bool) -> None:
        for r in sel:
            # 网络结果可能尚未入库（入库失败时）：先补一次再收藏
            self.storage.upsert_web([r])
            self.storage.set_favorite(r["infohash"], on)
            (self.model.favs.add if on else self.model.favs.discard)(r["infohash"])
        self.model.beginResetModel()
        self.model.endResetModel()
        self.status.setText(("已收藏" if on else "已取消收藏") + f" ×{len(sel)}")

    def _toggle_fav_selected(self) -> None:
        sel = self._selected()
        if not sel:
            return
        on = sel[0]["infohash"] not in self.model.favs
        self._set_fav(sel, on)

    def _open_selected(self) -> None:
        """把磁力交给系统默认 BT 客户端（magnet: 协议关联）。"""
        links = self._selected_links()
        if not links:
            return
        failed = 0
        for ln in links[:20]:   # 防误操作一次拉起上百个任务
            if not QDesktopServices.openUrl(QUrl(ln)):
                failed += 1
        self._copy_selected()   # 同时复制 + 标记已访问
        if failed:
            self.status.setText("⚠ 未找到关联 magnet: 的下载工具，已改为复制到剪贴板")
        else:
            self.status.setText(f"已交给下载工具 {min(len(links), 20)} 条（同时已复制）")

    # ---------- 内置下载器（v2.0） ----------

    def _ensure_downloader(self):
        """懒加载下载线程：第一次真正用到时才创建 + 启动（见 __init__ 注释）。"""
        if not downloader.HAS_LIBTORRENT:
            return None
        if self._downloader is None:
            self._downloader = downloader.DownloadWorker(
                self.storage, self.cfg, self._download_stop)
            self._downloader.start()
        return self._downloader

    def _download_builtin_selected(self) -> None:
        """把选中的磁力链接加入内置下载队列；与「用下载工具打开」并存，不互斥。"""
        sel = self._selected()
        if not sel:
            return
        if not downloader.HAS_LIBTORRENT:
            QMessageBox.warning(
                self, "内置下载器不可用",
                "未安装 libtorrent，无法使用内置下载器。\n"
                "仍可使用「用下载工具打开」交给系统默认的 BT 客户端下载。")
            return
        worker = self._ensure_downloader()
        save_dir = downloader.resolve_download_dir(self.cfg)
        added = 0
        for r in sel[:20]:   # 防误操作一次加入上百个任务
            ih = r.get("infohash")
            if not ih:
                continue
            worker.add_task(ih, r.get("name") or "", str(save_dir),
                            bool(self.cfg.get("download_seed_after_done", False)))
            added += 1
        if added:
            self.status.setText(f"已加入内置下载队列 {added} 条 → {save_dir}")
        else:
            self.status.setText("选中结果缺少 infohash，未能加入下载队列")

    def open_downloads(self) -> None:
        worker = self._ensure_downloader()
        DownloadDialog(worker, self.storage, self).exec()

    def _install_shortcuts(self) -> None:
        """常用快捷键：Ctrl+F 搜索框 / Ctrl+L 结果筛选 / Ctrl+C 复制 / Enter 下载 / Ctrl+D 收藏 / Esc 清筛选。"""
        def sc(key, fn, widget=None):
            s = QShortcut(QKeySequence(key), widget or self)
            if widget is not None:
                s.setContext(Qt.WidgetShortcut)
            s.activated.connect(fn)
        sc("Ctrl+F", lambda: (self.qedit.setFocus(), self.qedit.selectAll()))
        sc("Ctrl+L", lambda: (self.filter_edit.setFocus(), self.filter_edit.selectAll()))
        sc("Ctrl+D", self._toggle_fav_selected)
        sc("Ctrl+E", self.export_results)
        sc("Ctrl+C", self._copy_selected, self.table)
        sc("Return", self._open_selected, self.table)
        sc("Enter", self._open_selected, self.table)
        sc("Escape", self.filter_edit.clear, self.filter_edit)

    def _selected_links(self) -> list[str]:
        """当前选中行对应的磁力链接（多选=多条，顺序与表格一致）。"""
        return [magnet.build(it["infohash"], it.get("name"))
                for it in self._selected()]

    def _copy_selected(self) -> None:
        sel = self._selected()
        if not sel:
            return
        links = [magnet.build(it["infohash"], it.get("name")) for it in sel]
        # 多选时复制全部链接（每行一条），而不是只复制第一行
        QApplication.clipboard().setText("\n".join(links))
        # 点击过的结果：✓ 前缀 + 置灰。先批量加入集合再做一次模型重置，
        # 逐条 mark_visited 会触发 N 次全表重置并清空选择、回跳滚动位置
        touched = False
        for it in sel:
            if it["infohash"] not in self.model.visited:
                self.model.visited.add(it["infohash"])
                touched = True
            self.storage.mark_visited(it["infohash"])
        if touched:
            self.model.beginResetModel()
            self.model.endResetModel()
        if len(links) > 1:
            self.status.setText(f"已复制 {len(links)} 条磁力链接")
        else:
            self.status.setText(f"已复制: {links[0][:80]}…")

    # ---------- 爬虫控制 ----------

    def toggle_crawler(self) -> None:
        if self._pipeline and not self._pipeline.stop.is_set():
            self.crawl_btn.setEnabled(False)
            self.status.setText("正在停止爬虫…")
            threading.Thread(target=self._stop_async, daemon=True).start()
            return
        self.cfg = config.load()
        self._pipeline = Pipeline(db_path=config.DB_PATH)
        self._pipeline.start()
        self.crawl_btn.setText("停止爬虫")
        self.status.setText("爬虫已启动")

    def _stop_async(self) -> None:
        """后台线程执行停止，完成后经信号回到 UI 线程恢复按钮。"""
        self._pipeline.stop_and_join(8.0)
        self.crawler_stopped.emit()

    def _on_crawler_stopped(self) -> None:
        self.crawl_btn.setEnabled(True)
        self.crawl_btn.setText("启动爬虫")
        self.status.setText("爬虫已停止")

    def _refresh_stats(self) -> None:
        # v3 P0：每 30 个 tick（60s）检查一次监控任务命中，避免频繁查库
        self._watch_tick = getattr(self, "_watch_tick", 0) + 1
        if self._watch_tick % 30 == 0:
            self._check_watches()
        running = bool(self._pipeline and not self._pipeline.stop.is_set())
        try:
            data = json.loads(config.STATS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        total = data.get("total")
        parts = [
            "爬虫运行中" if running else "爬虫未运行",
            f"DHT 节点 {data.get('nodes', 0)}",
            f"已发现 {data.get('infohashes', 0)}",
        ]
        # BEP-51 主动采样指标（有采样才显示，避免干扰旧用户）
        if data.get("sample_hashes"):
            parts.append(f"主动采样 {data['sample_hashes']} 个 hash")
        parts.append(
            f"元数据 成功 {data.get('meta_ok', 0)} / 失败 {data.get('meta_fail', 0)}"
            f"（在途 {data.get('meta_pending', 0)}）")
        if total:
            parts.append(f"库中共 {total} 条")
        self.crawl_status.setText(" | ".join(parts))  # 常驻右侧，不挤占搜索状态

    def _restore_state(self) -> None:
        st = self.cfg.get("ui_state") or {}
        try:
            if st.get("geometry"):
                self.restoreGeometry(bytes.fromhex(st["geometry"]))
            if st.get("header"):
                self.table.horizontalHeader().restoreState(bytes.fromhex(st["header"]))
            for box, key in ((self.source_box, "source"), (self.type_box, "type"),
                             (self.order_box, "order")):
                i = box.findData(st.get(key))
                if i >= 0 and box.itemData(i) != FAV_KEY:
                    box.setCurrentIndex(i)
            self.group_cb.setChecked(bool(st.get("group")))
            self.filter_edit.setText(st.get("filter") or "")  # UI-3：筛选词持久化
        except Exception as e:
            log.warning("恢复界面状态失败: %s", e)

    def _save_state(self) -> None:
        try:
            self.cfg["ui_state"] = {
                "geometry": bytes(self.saveGeometry()).hex(),
                "header": bytes(self.table.horizontalHeader().saveState()).hex(),
                "source": self.source_box.currentData(),
                "type": self.type_box.currentData(),
                "order": self.order_box.currentData(),
                "group": self.group_cb.isChecked(),
                "filter": self.filter_edit.text(),  # UI-3
            }
            config.save(self.cfg)
        except Exception as e:
            log.warning("保存界面状态失败: %s", e)

    def closeEvent(self, event) -> None:
        self._save_state()
        if self._pipeline and not self._pipeline.stop.is_set():
            self._pipeline.stop_and_join(5.0)
        if self._downloader is not None:
            self._download_stop.set()
            self._downloader.join(5.0)
        self._pool.shutdown(wait=False, cancel_futures=True)
        self._health_pool.shutdown(wait=False, cancel_futures=True)
        headless_mod.shutdown()
        event.accept()

    # ---------- 导入 / 导出 / 设置 ----------

    def import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择磁力链接文件或种子文件", "",
            "支持的文件 (*.txt *.csv *.json *.torrent);;"
            "文本 (*.txt *.csv *.json);;种子文件 (*.torrent)")
        if not path:
            return
        if path.lower().endswith(".torrent"):
            # K-1：.torrent 直接导入——复用 bencode 解码，不走 DHT/libtorrent 流程
            from .. import torrentfile
            try:
                data = open(path, "rb").read()
            except OSError as e:
                QMessageBox.warning(self, "导入失败", f"读取文件失败：{e}")
                return
            meta = torrentfile.parse(data)
            if not meta or not meta.get("infohash"):
                QMessageBox.warning(self, "导入失败", "无法解析该 .torrent 文件（格式不符合规范）")
                return
            self.storage.save_metadata(
                meta["infohash"], meta["name"], meta["total_size"], meta["files"])
            QMessageBox.information(
                self, "导入完成",
                f"已导入种子「{meta['name'] or meta['infohash'][:12]}」"
                f"（{len(meta['files'])} 个文件）")
            self.do_search()
            return
        ok = bad = 0
        raw = open(path, "rb").read()
        text = None
        for enc in ("utf-8-sig", "gbk"):   # 国内常见 GBK 清单不再乱码
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw.decode("utf-8", errors="replace")
        if True:
            for line in text.splitlines():
                m = magnet.parse(line.strip())
                if m and m["infohash"]:
                    self.storage.upsert_magnet(m["infohash"], m["dn"], m["xl"])
                    ok += 1
                elif line.strip():
                    bad += 1
        QMessageBox.information(self, "导入完成", f"有效 {ok} 条，无效 {bad} 条")
        self.do_search()

    def export_results(self) -> None:
        path, sel = QFileDialog.getSaveFileName(
            self, "导出结果", "magnet_export", "CSV (*.csv);;JSON (*.json)")
        if not path:
            return
        rows = self.model.rows
        if path.lower().endswith(".json"):
            with open(path, "w", encoding="utf-8") as f:
                json.dump([dict(r) for r in rows], f,
                          ensure_ascii=False, indent=2)
        else:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(EXPORT_COLS)
                for r in rows:
                    # 网络源结果可能缺 file_count/ext（SearchResult 无此字段）
                    w.writerow([
                        r.get("name") or "",
                        r.get("total_size") or 0,
                        r.get("ext") or "",
                        r.get("source") or "",
                        "" if r.get("seeders") is None else r.get("seeders"),
                        r.get("discovered_at") or 0,
                        r["infohash"],
                        magnet.build(r["infohash"], r.get("name")),
                    ])
        self.status.setText(f"已导出 {len(rows)} 条 → {path}")

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.cfg, self)
        if dlg.exec() == QDialog.Accepted:
            self.cfg.update({
                "dht_port": dlg.port.value(), "out_pps": dlg.pps.value(),
                "meta_concurrency": dlg.conc.value(),
                "meta_timeout": dlg.timeout.value(),
                "bep51_sampling": dlg.bep51_cb.isChecked(),
                "dark_theme": dlg.dark_cb.isChecked(),
                "maid_greeting": dlg.maid_greeting_cb.isChecked(),
                "ai_endpoint": dlg.ai_endpoint_edit.text().strip(),
                "ai_model": dlg.ai_model_edit.text().strip(),
                "ai_key": dlg.ai_key_edit.text().strip(),
                "use_headless": dlg.headless_cb.isChecked(),
                "health_check_on_startup": dlg.health_start_cb.isChecked(),
                "proxy": dlg.proxy_edit.text().strip(),
                "web_sources": {sid: cb.isChecked() for sid, cb in dlg.src_checks},
                "download_dir": dlg.download_dir_edit.text().strip(),
                "download_max_concurrent": dlg.download_conc.value(),
                "download_seed_after_done": dlg.seed_after_done_cb.isChecked(),
            })
            config.save(self.cfg)
            set_network_proxy(self.cfg.get("proxy", ""))
            sources.RUNTIME["headless"] = bool(self.cfg.get("use_headless"))
            theme.apply(QApplication.instance(), bool(self.cfg.get("dark_theme", True)))
            if self._downloader is not None:
                self._downloader.apply_settings(self.cfg)  # 并发数等热更新，无需重启下载线程
            self.status.setText("设置已保存并立即生效（代理/无头/主题/下载并发）")

    def thumb_ready_emit_status(self, ok: bool, msg: str) -> None:
        """后台安装回调 → 回 UI 线程刷新状态栏。"""
        self.status_done.emit(ok, msg)


def run() -> int:
    app = QApplication(sys.argv)
    cfg = config.load()
    theme.apply(app, bool(cfg.get("dark_theme", True)))
    icon_path = config.ASSETS_DIR / "icon.ico"
    if icon_path.exists():
        from PySide6.QtGui import QIcon
        app.setWindowIcon(QIcon(str(icon_path)))
    win = MainWindow()
    win.show()

    # 开场特效：淡入 + 状态问候（v3 产品化文案，旧女仆问候改为可选）
    from PySide6.QtCore import QPropertyAnimation, QEasingCurve
    anim = QPropertyAnimation(win, b"windowOpacity")
    anim.setDuration(420)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.OutCubic)
    anim.start(QPropertyAnimation.DeleteWhenStopped)
    if cfg.get("maid_greeting", False):
        win.status.setText("主人，欢迎回来～ 已为您备好搜索，随时吩咐 ♡")
    else:
        win.status.setText("🕸 蛛丝马迹已就绪 · 沿线索织网，发现互联网的另一面")

    return app.exec()
