"""内置下载管理器：磁力/BT 真实下载（区别于 metadata.py 的"只取元数据，不取内容"）。

v2.0 第一阶段：产品从"纯检索工具"升级为"检索+下载一体"，本模块新增一条独立的
下载路径，与 metadata.py 的元数据抓取路径并存，互不影响：
    - 元数据抓取（metadata.py）：upload_mode + META_TMP_DIR 临时目录 + 短超时 + 抓完即删种
    - 真实下载（本模块）：不设 upload_mode，save_path 指向用户配置的下载目录，
      长期持有、不自动删除，由用户手动暂停/继续/删除

与 RESEARCH_v2_builtin_downloader.md 的一处工程取舍调整（§4.1 建议下载任务与元数据
抓取共享同一个 libtorrent session）：
    metadata.py 的 session 由 MetadataWorker.run() 在线程内部创建，生命周期与
    Pipeline（DHT 爬虫）的启动/停止强绑定——用户点"停止爬虫"就会连带销毁那个
    session。下载任务的生命周期必须独立于爬虫是否运行（很多用户可能从不启动
    爬虫，只用"搜索+下载"），如果共享同一个 session，会出现"停止爬虫"意外中断
    正在下载的任务这种不符合预期的耦合。因此本模块使用独立的第二个 session，
    下载任务的并发配额（active_downloads/active_limit）单独核算，不与
    meta_concurrency 争抢；代价是多一次 DHT bootstrap/监听端口，实测可忽略。
    此调整已如实记入 V2_DOWNLOADER_CHANGELOG.md。
"""
from __future__ import annotations

import logging
import threading
import time
import warnings
from pathlib import Path

from . import config

try:
    import libtorrent as lt
    HAS_LIBTORRENT = True
except ImportError:  # 未安装 libtorrent 时降级：下载功能不可用，但不影响搜索主功能
    lt = None
    HAS_LIBTORRENT = False

log = logging.getLogger(__name__)

_BOOTSTRAP = (
    ("dht.transmissionbt.com", 6881),
    ("router.utorrent.com", 6881),
    ("router.bittorrent.com", 6881),
)

# 任务状态机：排队中/下载中/已暂停/已完成/失败（与 UI 展示文案一一对应）
STATE_QUEUED = "queued"
STATE_DOWNLOADING = "downloading"
STATE_PAUSED = "paused"
STATE_COMPLETED = "completed"
STATE_ERROR = "error"

_POLL_INTERVAL = 0.5     # 主循环轮询间隔（秒）
_POST_UPDATES_INTERVAL = 1.0  # post_torrent_updates() 调用间隔，决定进度刷新频率


def resolve_download_dir(cfg: dict) -> Path:
    """下载保存目录：用户配置优先，留空回退到 config.DOWNLOAD_DIR，并确保存在。"""
    raw = (cfg.get("download_dir") or "").strip()
    d = Path(raw) if raw else config.DOWNLOAD_DIR
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        log.warning("下载目录创建失败（%s），回退默认目录: %s", d, e)
        d = config.DOWNLOAD_DIR
        d.mkdir(parents=True, exist_ok=True)
    return d


def _make_download_session(cfg: dict):
    """下载专用 libtorrent session，与 metadata.py 的 session 相互独立（见模块文档字符串）。"""
    ses = lt.session()
    s = dict(ses.get_settings())
    max_concurrent = max(1, int(cfg.get("download_max_concurrent", 3) or 3))
    s.update({
        "enable_upnp": False,
        "enable_natpmp": False,
        "enable_lsd": False,
        "listen_interfaces": "0.0.0.0:0",
        "connections_limit": 400,
        "active_downloads": max_concurrent,
        "active_limit": max_concurrent + 10,
        "alert_queue_size": 10000,
        "user_agent": "magent/0.1",
        "alert_mask": int(lt.alert.category_t.status_notification)
        | int(lt.alert.category_t.error_notification)
        | int(lt.alert.category_t.storage_notification),
    })
    ses.apply_settings(s)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        for host, port in _BOOTSTRAP:
            try:
                ses.add_dht_router(host, port)
            except Exception:
                continue
    return ses


class DownloadWorker(threading.Thread):
    """独立下载线程：与 MetadataWorker 平行，不共享并发配额（见模块文档字符串）。

    外部 API（add_task/pause/resume/remove/apply_settings/live_stats）可以从
    任意线程调用——libtorrent 的 session/torrent_handle 方法本身是线程安全的，
    这里额外用 self._lock 保护纯 Python 侧的 _handles/_ih_to_task/_live 字典。
    """

    def __init__(self, storage, cfg: dict, stop: threading.Event):
        super().__init__(name="download-worker", daemon=True)
        self.storage = storage
        self.cfg = cfg
        self.stop = stop
        self._handles: dict[int, object] = {}        # task_id -> torrent_handle
        self._handle_to_task: dict[object, int] = {}  # torrent_handle -> task_id
        self._ih_to_task: dict[str, int] = {}          # infohash -> task_id（去重）
        self._live: dict[int, dict] = {}                # task_id -> {progress, rate, upload_rate}
        self._lock = threading.Lock()
        self._ses = None
        self._ready = threading.Event()

    # ---------- 线程主循环 ----------

    def run(self) -> None:
        if not HAS_LIBTORRENT:
            log.warning("libtorrent 未安装，内置下载器不可用")
            return
        try:
            self._ses = _make_download_session(self.cfg)
        except Exception as e:
            log.error("创建下载 session 失败: %s", e)
            return
        self._ready.set()
        try:
            self._resume_pending()
            while not self.stop.is_set():
                try:
                    self._ses.post_torrent_updates()
                    self._pump()
                except Exception as e:  # 任何 alert 处理异常都不能打断下载主循环
                    log.warning("下载主循环异常: %s", e)
                time.sleep(_POLL_INTERVAL)
        finally:
            try:
                self._ses.pause()
            except Exception:
                pass

    def _resume_pending(self) -> None:
        """启动时把上次未完成的任务重新加回 session。

        注意：第一阶段未实现 save_resume_data 持久化（见 RESEARCH 文档 §1.2
        表格最后一行，列为后续增强项），重新 add_torrent 后 libtorrent 会对
        已有的 save_path 目录做一次分片校验（re-check）再续传，已下载的字节
        不会丢失，但重启后首次续传会有一次校验耗时。
        """
        try:
            rows = self.storage.list_download_tasks()
        except Exception as e:
            log.warning("读取历史下载任务失败: %s", e)
            return
        for row in rows:
            if row["state"] in (STATE_QUEUED, STATE_DOWNLOADING, STATE_PAUSED):
                self._add_handle(row["id"], row["infohash"], row["save_path"],
                                 paused=(row["state"] == STATE_PAUSED))

    # ---------- 对外 API ----------

    def add_task(self, infohash: str, name: str, save_path, seed_after_done: bool = False) -> int:
        """加入下载队列；同一 infohash 重复提交直接复用已有任务，不重复下载。"""
        infohash = (infohash or "").lower()
        with self._lock:
            existing = self._ih_to_task.get(infohash)
        if existing is not None:
            return existing
        task_id = self.storage.add_download_task(infohash, name, save_path, seed_after_done)
        if not HAS_LIBTORRENT:
            self.storage.set_download_error(task_id, "libtorrent 未安装，无法下载")
            return task_id
        if self._ready.wait(5.0) and self._ses is not None:
            self._add_handle(task_id, infohash, save_path)
        # session 还没就绪（极端情况：线程刚 start 还没跑到 _ready.set()）：
        # 任务已落库为 queued，等 _resume_pending 在线程启动后首轮捞起——
        # 但 _resume_pending 只在 run() 开头跑一次，此处兜底防止任务卡死：
        elif self._ses is not None:
            self._add_handle(task_id, infohash, save_path)
        return task_id

    def _add_handle(self, task_id: int, infohash: str, save_path, paused: bool = False) -> None:
        try:
            atp = lt.parse_magnet_uri(f"magnet:?xt=urn:btih:{infohash}")
            atp.save_path = str(save_path)
            # 关键区别于 metadata.py：不设 upload_mode，真正下载内容
            if paused:
                atp.flags |= lt.torrent_flags.paused
            h = self._ses.add_torrent(atp)
            with self._lock:
                self._handles[task_id] = h
                self._handle_to_task[h] = task_id
                self._ih_to_task[infohash] = task_id
            self.storage.set_download_state(
                task_id, STATE_PAUSED if paused else STATE_DOWNLOADING)
        except Exception as e:
            self.storage.set_download_error(task_id, f"{type(e).__name__}: {e}")

    def pause(self, task_id: int) -> None:
        h = self._handles.get(task_id)
        if h is None:
            return
        try:
            h.pause()
            self.storage.set_download_state(task_id, STATE_PAUSED)
        except Exception as e:
            self.storage.set_download_error(task_id, f"{type(e).__name__}: {e}")

    def resume(self, task_id: int) -> None:
        h = self._handles.get(task_id)
        if h is None:
            return
        try:
            h.resume()
            self.storage.set_download_state(task_id, STATE_DOWNLOADING)
        except Exception as e:
            self.storage.set_download_error(task_id, f"{type(e).__name__}: {e}")

    def remove(self, task_id: int, delete_files: bool = False) -> None:
        """删除任务；delete_files=True 时连已下载的文件一起删（UI 必须先二次确认）。"""
        with self._lock:
            h = self._handles.pop(task_id, None)
            if h is not None:
                self._handle_to_task.pop(h, None)
            for ih, tid in list(self._ih_to_task.items()):
                if tid == task_id:
                    self._ih_to_task.pop(ih, None)
            self._live.pop(task_id, None)
        if h is not None and self._ses is not None:
            try:
                if delete_files:
                    self._ses.remove_torrent(h, lt.options_t.delete_files)
                else:
                    self._ses.remove_torrent(h)
            except Exception as e:
                log.warning("remove_torrent 失败（不影响任务记录删除）: %s", e)
        try:
            self.storage.delete_download_task(task_id)
        except Exception as e:
            log.warning("删除下载任务记录失败: %s", e)

    def apply_settings(self, cfg: dict) -> None:
        """设置对话框保存后调用：并发数等可热更新设置，无需重启下载线程。"""
        self.cfg = cfg
        if self._ses is None:
            return
        try:
            max_concurrent = max(1, int(cfg.get("download_max_concurrent", 3) or 3))
            self._ses.apply_settings({
                "active_downloads": max_concurrent,
                "active_limit": max_concurrent + 10,
            })
        except Exception as e:
            log.warning("热更新下载并发设置失败: %s", e)

    def live_stats(self) -> dict:
        """task_id -> {progress, rate, upload_rate}；仅内存态，重启后清零（符合预期）。"""
        with self._lock:
            return dict(self._live)

    # ---------- alert 处理 ----------

    def _pump(self) -> None:
        if self._ses is None:
            return
        for alert in self._ses.pop_alerts():
            try:
                self._handle_alert(alert)
            except Exception as e:
                log.warning("处理下载 alert 异常: %s", e)

    def _task_id_for_handle(self, handle) -> int | None:
        with self._lock:
            return self._handle_to_task.get(handle)

    def _handle_alert(self, alert) -> None:
        if isinstance(alert, lt.state_update_alert):
            self._on_state_update(alert)
        elif isinstance(alert, lt.torrent_finished_alert):
            self._on_finished(alert)
        elif isinstance(alert, lt.torrent_error_alert):
            self._on_error(alert)
        elif hasattr(lt, "file_error_alert") and isinstance(alert, lt.file_error_alert):
            self._on_error(alert)
        # torrent_removed_alert：内存态已在 remove() 里同步清理，这里无需处理

    def _on_state_update(self, alert) -> None:
        """state_update_alert 只在调用 post_torrent_updates() 后才会产生。

        瞬时速度只写内存（self._live），进度（downloaded/total_size）按本次
        alert 批量落库一次——天然对齐 _POST_UPDATES_INTERVAL 的节奏，不会
        每个 alert 都写盘。
        """
        batch = []
        with self._lock:
            for status in alert.status:
                task_id = self._handle_to_task.get(status.handle)
                if task_id is None:
                    continue
                progress = float(status.progress)
                total = int(status.total_wanted or 0)
                downloaded = int(status.total_wanted_done or 0)
                self._live[task_id] = {
                    "progress": progress,
                    "rate": int(status.download_rate),
                    "upload_rate": int(status.upload_rate),
                }
                batch.append((task_id, downloaded, total))
        if batch:
            self.storage.update_download_progress_batch(batch)

    def _on_finished(self, alert) -> None:
        task_id = self._task_id_for_handle(alert.handle)
        if task_id is None:
            return
        row = self.storage.get_download_task(task_id)
        seed_after_done = bool(row and row.get("seed_after_done"))
        if not seed_after_done:
            try:
                alert.handle.pause()
            except Exception:
                pass
        self.storage.set_download_state(task_id, STATE_COMPLETED)
        with self._lock:
            live = self._live.get(task_id)
            if live is not None:
                live["progress"] = 1.0
                live["rate"] = 0

    def _on_error(self, alert) -> None:
        task_id = self._task_id_for_handle(getattr(alert, "handle", None))
        if task_id is None:
            return
        try:
            msg = alert.message()
        except Exception:
            msg = str(alert)
        self.storage.set_download_error(task_id, msg)
