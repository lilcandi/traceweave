"""JavDB 独立窗口：番号搜索 / 每日热榜 / 每日新片 + 详情磁力/预览图/评论。

需在设置里配置网络代理（javdb.com 被墙）。
"""
from __future__ import annotations

import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import config, javdb
from .. import headless as headless_mod

# QPixmap 是重量级原生资源，必须限长（长期浏览热榜/搜索结果否则只增不减）
_PIX_CACHE_CAP = 300
_MEM_COVERS: dict[str, QPixmap] = {}
_MEM_PREVIEWS: dict[str, QPixmap] = {}


def _memo_put(cache: dict, key: str, val: QPixmap) -> None:
    cache[key] = val
    while len(cache) > _PIX_CACHE_CAP:
        cache.pop(next(iter(cache)))


class JavdbWindow(QDialog):
    # 事件总线：tag 前缀区分类型（search:{token} / cover:{url} / detail:{token} / list:{kind}:{token}）
    evt = Signal(str, object)

    def __init__(self, query: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("🎀 JavDB 番号搜索")
        self.resize(1080, 700)
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="javdb")
        self._token = 0          # 详情轮次
        self._list_token = 0     # 列表轮次
        self._list_kind = "search"
        self._last_row = None    # 最近点击的行（登录后刷新详情用）
        self._current_cover = ""
        self._big_dialogs: list = []   # 持有大图窗口引用，避免被 GC（见 _open_big_dialog）
        self._results: list[dict] = []
        self._cover_dir = config.DATA_DIR / "javdb_covers"
        self.evt.connect(self._on_evt)

        v = QVBoxLayout(self)

        # 列表源切换
        tabs = QHBoxLayout()
        self.src_buttons: dict[str, QPushButton] = {}
        for kind, label in (("search", "🔍 搜索结果"), ("daily", "🔥 每日热榜"),
                            ("new", "🆕 每日新片")):
            b = QPushButton(label)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=kind: self._switch_list(k))
            tabs.addWidget(b)
            self.src_buttons[kind] = b
        self.kind_box = QComboBox()
        for label, val in (("全部分类", ""), ("有码", "censored"), ("无码", "uncensored")):
            self.kind_box.addItem(label, val)
        self.kind_box.setToolTip("热榜/新片的分类过滤")
        self.kind_box.currentIndexChanged.connect(
            lambda: self._switch_list(self._list_kind))
        tabs.addWidget(self.kind_box)
        tabs.addStretch(1)
        v.addLayout(tabs)

        bar = QHBoxLayout()
        self.qedit = QLineEdit(query, placeholderText="输入番号或关键词，如 SONE-248…")
        self.qedit.returnPressed.connect(self.do_search)
        self.login_btn = QPushButton("🔑 登录")
        self.login_btn.setToolTip(
            "弹出浏览器登录 JavDB（一次即可，会话长期保存）。\n"
            "登录后可见：用户短评（磁力与预览图无需登录也能看到）。\n"
            "登录成功后会自动完成，无需手动关闭浏览器窗口。")
        self.login_btn.clicked.connect(self.open_login)
        btn = QPushButton("搜索")
        btn.setObjectName("primaryBtn")
        btn.clicked.connect(self.do_search)
        self.missav_btn = QPushButton("🔗 MissAV")
        self.missav_btn.setToolTip("在浏览器打开 MissAV 搜索当前关键词 / 番号")
        self.missav_btn.clicked.connect(self.open_missav)
        bar.addWidget(self.qedit, 1)
        bar.addWidget(self.login_btn)
        bar.addWidget(self.missav_btn)
        bar.addWidget(btn)
        v.addLayout(bar)
        self._refresh_login_btn()

        splitter = QSplitter(Qt.Horizontal)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["封面", "番号", "标题"])
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 90)
        self.table.setColumnWidth(1, 110)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.clicked.connect(self._on_row_clicked)
        lw = QWidget()
        lv = QVBoxLayout(lw)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(self.table)
        splitter.addWidget(lw)

        # 详情面板
        dv = QWidget()
        d = QVBoxLayout(dv)
        top = QHBoxLayout()
        self.cover_lbl = QLabel("选择结果\n查看详情")
        self.cover_lbl.setObjectName("prev_img")
        self.cover_lbl.setAlignment(Qt.AlignCenter)
        self.cover_lbl.setFixedSize(180, 250)
        self.cover_lbl.setCursor(Qt.PointingHandCursor)
        self.cover_lbl.mousePressEvent = lambda _e: self._show_big(
            getattr(self, "_current_cover", ""), "海报")
        top.addWidget(self.cover_lbl)
        tinfo = QVBoxLayout()
        self.title_lbl = QLabel("")
        self.title_lbl.setWordWrap(True)
        self.title_lbl.setObjectName("prev_name")
        self.info_lbl = QLabel("")
        self.info_lbl.setWordWrap(True)
        tinfo.addWidget(self.title_lbl)
        tinfo.addWidget(self.info_lbl)
        tinfo.addStretch(1)
        top.addLayout(tinfo, 1)
        d.addLayout(top)

        # 预览图条
        prev_holder = QWidget()
        self.prev_hbox = QHBoxLayout(prev_holder)
        self.prev_hbox.setContentsMargins(0, 2, 0, 2)
        self.prev_hbox.setSpacing(4)
        self.prev_scroll = QScrollArea()
        # 必须为 True：为 False 时 QScrollArea 只在 setWidget 那一刻采纳 sizeHint，
        # 而那时 holder 还是空的（实测卡在 0x4），之后加进来的缩略图全被压成 0x0 → 看不见。
        # True 会让 holder 按子控件最小尺寸撑开，从而正常横向滚动。
        self.prev_scroll.setWidgetResizable(True)
        self.prev_scroll.setWidget(prev_holder)
        self.prev_scroll.setFixedHeight(104)
        self.prev_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.prev_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        d.addWidget(QLabel("预览图（点击查看大图）"))
        d.addWidget(self.prev_scroll)

        self.mag_table = QTableWidget(0, 5)
        self.mag_table.setHorizontalHeaderLabels(["磁力名称", "大小", "日期", "标签", "操作"])
        self.mag_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.mag_table.setEditTriggers(QTableWidget.NoEditTriggers)
        d.addWidget(self.mag_table, 3)

        self.comments_lbl = QLabel("")
        self.comments_lbl.setWordWrap(True)
        self.comments_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        d.addWidget(QLabel("评论"))
        d.addWidget(self.comments_lbl, 2)
        splitter.addWidget(dv)
        splitter.setStretchFactor(0, 6)
        splitter.setStretchFactor(1, 5)
        v.addWidget(splitter, 1)

        self.status = QLabel("需在设置里配置网络代理（javdb.com 被墙）")
        v.addWidget(self.status)

        if query:
            self.qedit.setText(query)
        self._switch_list("search")

    # ---------- 列表加载（搜索/热榜/新片） ----------

    def _switch_list(self, kind: str) -> None:
        self._list_kind = kind
        for k, b in self.src_buttons.items():
            b.setChecked(k == kind)
        if kind == "search":
            q = self.qedit.text().strip()
            if not q:
                self.status.setText("输入番号后点搜索")
                return
            self.do_search()
            return
        self._list_token += 1
        token = self._list_token
        self.table.setRowCount(0)
        self.status.setText("加载中…")
        cat = self.kind_box.currentData() or ""
        fn = (lambda: javdb.ranking("daily", cat)) if kind == "daily" \
            else (lambda: javdb.new_releases(cat))
        self._pool.submit(self._list_task, kind, token, fn)

    def _list_task(self, kind: str, token: int, fn) -> None:
        try:
            results = fn()
        except Exception as e:
            results = []
            self.evt.emit(f"list:{kind}:{token}", (results, f"{type(e).__name__}: {e}"))
            return
        self.evt.emit(f"list:{kind}:{token}", (results, ""))

    def do_search(self) -> None:
        q = self.qedit.text().strip()
        if not q:
            return
        for k, b in self.src_buttons.items():
            b.setChecked(k == "search")
        self._list_token += 1
        token = self._list_token
        self.table.setRowCount(0)
        self.status.setText("搜索中…（走设置里的网络代理）")
        self._pool.submit(self._search_task, token, q)

    def _search_task(self, token: int, q: str) -> None:
        try:
            results = javdb.search(q)
            err = ""
        except Exception as e:
            results, err = [], f"{type(e).__name__}: {e}"
        self.evt.emit(f"list:search:{token}", (results, err))

    # ---------- 结果渲染与封面 ----------

    def _render_list(self, results: list[dict], err: str, head: str) -> None:
        self._results = results
        self.table.setRowCount(len(results))
        for i, r in enumerate(results):
            it_code = QTableWidgetItem(r["code"])
            it_title = QTableWidgetItem(r["title"])
            it_title.setToolTip(r["title"])
            self.table.setItem(i, 1, it_code)
            self.table.setItem(i, 2, it_title)
            self.table.setRowHeight(i, 86)
        if err:
            self.status.setText(f"加载失败（检查代理设置）: {err[:60]}")
        else:
            n = len(results)
            self.status.setText(f"{head}：共 {n} 条" if n else f"{head}：没有结果")
        for r in self._results:
            self._pool.submit(self._load_cover, r["v_url"], r["cover"])

    def _load_cover(self, v_url: str, cover_url: str) -> None:
        if cover_url not in _MEM_COVERS:
            try:
                data = javdb.fetch_image(cover_url)
            except Exception:
                data = None  # 失败也缓存空图，避免每次渲染都重试打爆网络
            pm = QPixmap()
            if data:
                pm.loadFromData(data)
            _memo_put(_MEM_COVERS, cover_url, pm if not pm.isNull() else QPixmap())
        self.evt.emit(f"cover:{cover_url}", None)

    def _apply_cover(self, cover_url: str) -> None:
        pm = _MEM_COVERS.get(cover_url)
        if pm is None or pm.isNull():
            return
        for i, r in enumerate(self._results):
            if r["cover"] == cover_url and i < self.table.rowCount():
                self.table.setItem(
                    i, 0, QTableWidgetItem(
                        QIcon(pm.scaled(60, 82, Qt.KeepAspectRatio,
                                        Qt.SmoothTransformation)), ""))

    # ---------- 详情 ----------

    def open_missav(self) -> None:
        """用当前搜索词在浏览器打开 MissAV 搜索页。

        用当前输入框内容（没有就用当前选中行的番号），实测
        https://missav.ws/search/<词> 返回真实结果页。
        """
        q = self.qedit.text().strip()
        if not q and self._last_row is not None:
            i = self._last_row.row()
            if 0 <= i < len(self._results):
                q = self._results[i].get("code") or ""
        if not q:
            self.status.setText("请先输入关键词或选中一条结果")
            return
        url = "https://missav.ws/search/" + urllib.parse.quote(q)
        QDesktopServices.openUrl(QUrl(url))
        self.status.setText(f"已在浏览器打开 MissAV 搜索: {q}")

    def _refresh_login_btn(self) -> None:
        """按是否已有登录态刷新按钮文案。不查网络，只读本地 cookie。

        没有这一步时，登录成功后界面完全没有视觉变化，用户会以为"没生效"。
        """
        if headless_mod.has_saved_login():
            self.login_btn.setText("✅ 已登录")
        else:
            self.login_btn.setText("🔑 登录")

    def open_login(self) -> None:
        # 已登录就别再弹登录页（用户明确反馈过"再点登录还要重新登录"很烦）
        if headless_mod.has_saved_login():
            self.status.setText("✅ 已经是登录状态（如需换账号，先删除 "
                                "%LOCALAPPDATA%\\magent\\browser_profile）")
            self._refresh_login_btn()
            return
        ok, msg = headless_mod.is_available()
        if not ok:
            if "未安装 playwright" in msg:
                self.status.setText(f"无法打开登录窗口: {msg}")
                return
            # 内核缺失（尤其便携版首次使用）：自动下载，完成后继续登录
            self.status.setText("首次使用，正在下载浏览器内核（约 150MB，请稍候）…")
            self.login_btn.setEnabled(False)

            def _after_install(ok2: bool, msg2: str) -> None:
                self.evt.emit("browser_ready", (ok2, msg2))

            headless_mod.ensure_browser_async(_after_install)
            return
        self._start_login()

    def _start_login(self) -> None:
        self.status.setText("已打开登录窗口：登录成功后会自动完成，直接回本窗口即可。")
        self.login_btn.setEnabled(False)
        headless_mod.session_login(
            "https://javdb.com/login",
            on_done=lambda ok2, msg2: self.evt.emit("login_done", (ok2, msg2)))

    def _on_browser_ready(self, payload) -> None:
        """内核下载结束：成功则继续登录，失败则如实报错。"""
        ok, msg = payload
        if not ok:
            self.login_btn.setEnabled(True)
            self.status.setText(f"浏览器内核下载失败: {msg}")
            return
        self._start_login()

    def _on_login_done(self, payload) -> None:
        ok, msg = payload
        self.login_btn.setEnabled(True)
        if not ok:
            self.status.setText(f"登录异常: {msg}")
        elif msg:
            # 流程跑完但没检测到登录态——如实提示，不谎报成功
            self.status.setText(f"⚠️ {msg}")
        else:
            self.status.setText("✅ 登录完成，会话已保存。")
        self._refresh_login_btn()
        # 刷新详情：登录后短评才可见。
        # 用户没点过表格行时也要刷新——否则登录完界面"没变化"（曾因此被反馈为登录失败）。
        if self._last_row is not None:
            self._on_row_clicked(self._last_row)
        elif self.mag_table.rowCount() or self._results:
            self.mag_table.setRowCount(0)  # 清掉旧的无评论详情，提示用户重选一行
            self.comments_lbl.setText("已登录，重新点选任意结果即可看到短评。")

    def _on_row_clicked(self, index) -> None:
        if not (0 <= index.row() < len(self._results)):
            return
        self._last_row = index
        r = self._results[index.row()]
        self._token += 1
        token = self._token
        self.title_lbl.setText(r["title"])
        self.info_lbl.setText("加载详情…")
        self.mag_table.setRowCount(0)
        self.comments_lbl.setText("")
        self._clear_previews()
        self._current_cover = r["cover"]
        self._pool.submit(self._detail_task, token, r["v_url"])

    def _detail_task(self, token: int, v_url: str) -> None:
        d = None
        try:
            d = javdb.detail(v_url)  # 直连/代理 HTTP（快）
        except Exception:
            pass
        if d is None or (not d["magnets"] and not d["previews"]):
            # 内容疑似被登录墙拦下 → 经持久化会话整页重试
            try:
                d2 = javdb.detail_via_session(v_url)
                if d2["magnets"] or d2["previews"] or d2["comments"] or d is None:
                    d = d2
            except Exception as e:
                if d is None:
                    d = {"title": "", "cover": "", "info": f"加载失败: {e}",
                         "magnets": [], "previews": [], "comments": []}
        # 短评是懒加载的，匿名页面里恒为空，必须单独经会话取。
        # 注意不能只在"整页都空"时才走会话——磁力通常匿名就有，
        # 那样会永远拿不到评论（用户反馈"登录后还是没变化"的真正原因）。
        if d is not None and not d.get("comments") and headless_mod.has_saved_login():
            try:
                d["comments"] = javdb.fetch_comments(v_url)
            except Exception:
                pass
        self.evt.emit(f"detail:{token}", d)

    def _render_detail(self, token: int, d: dict) -> None:
        if token != self._token:
            return
        self.title_lbl.setText(d["title"] or "（无标题）")
        self.info_lbl.setText(d["info"])
        self._current_cover = d["cover"] or getattr(self, "_current_cover", "")
        if d["cover"]:
            pm = _MEM_COVERS.get(d["cover"])
            if pm and not pm.isNull():
                self.cover_lbl.setPixmap(pm.scaledToHeight(250, Qt.SmoothTransformation))
        # 预览图条
        self._clear_previews()
        for p in d["previews"][:14]:
            self._pool.submit(self._load_preview, p["big"], p["thumb"])
        if not d["previews"]:
            lbl = QLabel("该资源无预览图")
            lbl.setStyleSheet("color: #77778a;")
            self.prev_hbox.addWidget(lbl)
        # 磁力
        self.mag_table.setRowCount(len(d["magnets"]))
        for i, mg in enumerate(d["magnets"]):
            size = f"{mg['size_mb']/1024:.1f}GB" if mg["size_mb"] >= 1024 \
                else f"{mg['size_mb']}MB"
            self.mag_table.setItem(i, 0, QTableWidgetItem(mg["name"]))
            self.mag_table.setItem(i, 1, QTableWidgetItem(size))
            self.mag_table.setItem(i, 2, QTableWidgetItem(mg["date"]))
            self.mag_table.setItem(i, 3, QTableWidgetItem(" ".join(mg["tags"])))
            self.mag_table.setRowHeight(i, 32)
            btn = QPushButton("复制磁力")
            btn.clicked.connect(
                lambda _=False, link=mg["link"]: self._copy_magnet(link))
            self.mag_table.setCellWidget(i, 4, btn)
        if not d["magnets"]:
            self.mag_table.setRowCount(1)
            self.mag_table.setItem(0, 0, QTableWidgetItem("（未找到磁力链接）"))
        # 评论
        if d["comments"]:
            self.comments_lbl.setText("\n".join(
                f"· {c}" for c in d["comments"][:8]))
        else:
            self.comments_lbl.setText("暂无评论（部分评论需登录后可见）")

    # ---------- 预览图 / 大图 ----------

    def _clear_previews(self) -> None:
        while self.prev_hbox.count():
            item = self.prev_hbox.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _load_preview(self, big: str, thumb: str) -> None:
        if thumb not in _MEM_PREVIEWS:
            try:
                data = javdb.fetch_image(thumb)
                if not data:
                    from .. import headless as _hl
                    data = _hl.session_get_bytes(thumb, 20)  # 浏览器 TLS 兜底
            except Exception:
                data = None
            pm = QPixmap()
            if data:
                pm.loadFromData(data)
            _memo_put(_MEM_PREVIEWS, thumb, pm if not pm.isNull() else QPixmap())
        self.evt.emit("preview", (big, thumb))

    def _add_preview(self, big: str, thumb: str) -> None:
        pm = _MEM_PREVIEWS.get(thumb)
        if pm is None or pm.isNull():
            return
        lbl = QLabel()
        lbl.setPixmap(pm.scaledToHeight(92, Qt.SmoothTransformation))
        lbl.setCursor(Qt.PointingHandCursor)
        lbl.mousePressEvent = self._make_preview_click(big)
        self.prev_hbox.addWidget(lbl)

    def _make_preview_click(self, big: str):
        def _handler(_e) -> None:
            self._show_big(big, "预览图")
        return _handler

    def _open_big_dialog(self, pm, kind: str) -> None:
        """弹出大图窗口。

        必须把对话框存到 self 上：局部变量在函数返回后就被 Python 回收，
        窗口会瞬间消失（实测 topLevelWidgets 里一个都不剩）——
        这正是"点击大图查看不了"的原因。
        """
        scr = QGuiApplication.primaryScreen().availableGeometry()
        dlg = QDialog(self)
        dlg.setWindowTitle(f"{kind} — 点击图片或按 Esc 关闭")
        v = QVBoxLayout(dlg)
        lbl = QLabel()
        lbl.setPixmap(pm.scaled(scr.width() - 80, scr.height() - 80,
                                Qt.KeepAspectRatio, Qt.SmoothTransformation))
        lbl.setAlignment(Qt.AlignCenter)
        v.addWidget(lbl)
        dlg.setAttribute(Qt.WA_DeleteOnClose, False)
        # 持有引用，避免被 GC；关闭时再释放
        self._big_dialogs.append(dlg)
        dlg.finished.connect(lambda _=0, w=dlg: self._release_big_dialog(w))
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _release_big_dialog(self, dlg) -> None:
        try:
            self._big_dialogs.remove(dlg)
        except ValueError:
            pass

    def _show_big(self, url: str, kind: str) -> None:
        """后台下载大图 → 事件回 UI 线程弹出查看窗口。"""
        if not url:
            # 之前这里静默失败，用户以为点击没反应
            self.status.setText(f"{kind}还没加载好，请先点选一条结果")
            return
        # 已下载过就直接弹，不再发一次网络请求
        cached = (_MEM_COVERS if kind == "海报" else _MEM_PREVIEWS).get(url)
        if cached is not None and not cached.isNull():
            self._open_big_dialog(cached, kind)
            return
        self.status.setText(f"加载{kind}大图…")
        self._pool.submit(self._big_task, url, kind)

    def _big_task(self, url: str, kind: str):
        try:
            data = javdb.fetch_image(url, 25)
        except Exception:
            data = None  # 网络异常也走"加载失败"分支，状态栏不永久卡住
        pm = QPixmap()
        if data:
            pm.loadFromData(data)
        self.evt.emit(f"bigimg:{kind}", pm if not pm.isNull() else None)

    # ---------- 事件分发（工作线程 → UI 线程） ----------

    def _on_evt(self, tag: str, payload) -> None:
        if tag.startswith("list:"):
            _, kind, token = tag.split(":", 2)
            head = {"daily": "🔥 每日热榜", "new": "🆕 每日新片",
                    "search": "搜索结果"}.get(kind, kind)
            self._render_list(payload[0], payload[1], head)
        elif tag.startswith("cover:"):
            self._apply_cover(tag[6:])
        elif tag == "preview":
            big, thumb = payload
            self._add_preview(big, thumb)
        elif tag.startswith("detail:"):
            self._render_detail(int(tag.split(":")[1]), payload)
        elif tag.startswith("bigimg:"):
            # emit 侧 payload 是单个 QPixmap/None，kind 从 tag 里解出
            kind = tag.split(":", 1)[1]
            if payload is None:
                self.status.setText(f"{kind}大图加载失败")
                return
            self._open_big_dialog(payload, kind)
        elif tag == "login_done":
            self._on_login_done(payload)
        elif tag == "browser_ready":
            self._on_browser_ready(payload)

    @staticmethod
    def _copy_magnet(link: str) -> None:
        QGuiApplication.clipboard().setText(link)

    def closeEvent(self, event) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
        # 主窗口关闭时一并收掉大图窗口（它们是 self 的子窗口，不关会残留）
        for d in list(self._big_dialogs):
            try:
                d.close()
            except Exception:
                pass
        self._big_dialogs.clear()
        event.accept()
