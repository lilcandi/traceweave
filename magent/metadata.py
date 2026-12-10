"""libtorrent 元数据抓取器：BEP-9 ut_metadata，仅取元数据块，不下载内容。"""
from __future__ import annotations

import threading
import time
import warnings

from . import config

try:
    import libtorrent as lt
    HAS_LIBTORRENT = True
except ImportError:  # 未安装 libtorrent 时降级为“仅嗅探”模式
    lt = None
    HAS_LIBTORRENT = False


_BOOTSTRAP = (
    ("dht.transmissionbt.com", 6881),
    ("router.utorrent.com", 6881),
    ("router.bittorrent.com", 6881),
)


def _ih_hex(handle) -> str:
    """兼容不同 libtorrent 版本取 infohash hex。"""
    try:
        return str(handle.info_hashes().v1)
    except Exception:
        return str(handle.info_hash())


def _make_session(cfg: dict):
    """lt 2.1+ 移除了 settings_pack，改用默认构造 + apply_settings(dict)。"""
    ses = lt.session()
    s = dict(ses.get_settings())
    s.update({
        "enable_upnp": False,
        "enable_natpmp": False,
        "enable_lsd": False,
        "listen_interfaces": "0.0.0.0:0",
        "connections_limit": 800,
        "active_limit": int(cfg["meta_concurrency"]) + 20,
        "alert_queue_size": 10000,
        "user_agent": "magent/0.1",
        "alert_mask": int(lt.alert.category_t.status_notification)
        | int(lt.alert.category_t.error_notification),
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


class MetadataWorker(threading.Thread):
    """轮询 DB 待抓队列 → add_torrent(upload_mode) → 收元数据 → 入库移除。"""

    def __init__(self, storage, cfg: dict, stats: dict, stop: threading.Event):
        super().__init__(name="meta-worker", daemon=True)
        self.storage = storage
        self.cfg = cfg
        self.stats = stats
        self.stop = stop

    def run(self) -> None:
        if not HAS_LIBTORRENT:
            self.stats["meta_error"] = "libtorrent 未安装，运行在仅嗅探模式"
            return
        ses = _make_session(self.cfg)
        inflight: dict[str, list] = {}  # infohash -> [handle, deadline]
        try:
            while not self.stop.is_set() or inflight:
                self._fill(ses, inflight)
                self._pump(ses, inflight)
                time.sleep(0.25)
        finally:
            try:
                ses.pause()
            except Exception:
                pass

    def _fill(self, ses, inflight: dict) -> None:
        slots = int(self.cfg["meta_concurrency"]) - len(inflight)
        if slots <= 0:
            return
        candidates = self.storage.pending(slots, int(self.cfg["meta_attempts"]), set(inflight))
        for ih in candidates:
            try:
                atp = lt.parse_magnet_uri(f"magnet:?xt=urn:btih:{ih}")
                atp.save_path = str(config.META_TMP_DIR)
                atp.flags |= lt.torrent_flags.upload_mode  # 关键：只取元数据不取内容
                h = ses.add_torrent(atp)
                inflight[ih] = [
                    h,
                    time.monotonic() + float(self.cfg["meta_timeout"]),
                ]
            except Exception:
                self.storage.bump_attempts(ih)
                self.stats["meta_fail"] = self.stats.get("meta_fail", 0) + 1
        self.stats["meta_pending"] = len(inflight)

    def _pump(self, ses, inflight: dict) -> None:
        for alert in ses.pop_alerts():
            if isinstance(alert, lt.metadata_received_alert):
                ih = _ih_hex(alert.handle)
                entry = inflight.pop(ih, None)
                if entry is None:
                    continue
                meta = self._extract(alert.handle)
                if meta:
                    name, total, files = meta
                    self.storage.save_metadata(ih, name, total, files)
                    self.stats["meta_ok"] = self.stats.get("meta_ok", 0) + 1
                else:
                    self.storage.bump_attempts(ih)
                    self.stats["meta_fail"] = self.stats.get("meta_fail", 0) + 1
                self._remove(ses, entry[0])
        now = time.monotonic()
        for ih, (handle, deadline) in list(inflight.items()):
            if now > deadline:
                inflight.pop(ih, None)
                self._remove(ses, handle)
                self.storage.bump_attempts(ih)
                self.stats["meta_fail"] = self.stats.get("meta_fail", 0) + 1
        self.stats["meta_pending"] = len(inflight)

    def _extract(self, handle):
        try:
            ti = handle.torrent_file()
            if ti is None:
                return None
            name = ti.name() or ""
            total = int(ti.total_size())
            files: list = []
            try:
                fs = ti.files()
                for i in range(min(fs.num_files(), 1000)):
                    files.append((fs.file_path(i), int(fs.file_size(i))))
            except Exception:
                pass
            return name, total, files
        except Exception:
            return None

    @staticmethod
    def _remove(ses, handle) -> None:
        try:
            ses.remove_torrent(handle, lt.options_t.delete_files)
        except Exception:
            try:
                ses.remove_torrent(handle)
            except Exception:
                pass
