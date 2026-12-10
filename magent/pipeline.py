"""管线编排：Spider 线程 + DbWriter 线程 + MetadataWorker 线程 + 统计写盘。"""
from __future__ import annotations

import json
import queue
import threading
import time

from . import config
from .dht.spider import run_spider_thread
from .metadata import MetadataWorker
from .storage import Storage

_WRITE_BATCH = 500
_WRITE_INTERVAL = 0.5
_STATS_INTERVAL = 2.0


class Pipeline:
    """组合核心三线程；生命周期由 CLI/UI 控制。"""

    def __init__(self, cfg: dict | None = None, db_path=None):
        self.cfg = cfg or config.load()
        self.storage = Storage(db_path or config.DB_PATH)
        self.sink: queue.Queue = queue.Queue(maxsize=20000)
        self.stats: dict = {
            "started_at": time.time(),
            "recv": 0, "sent": 0, "dropped": 0,
            "infohashes": 0, "nodes": 0,
            "meta_ok": 0, "meta_fail": 0, "meta_pending": 0,
        }
        self.stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        self.stop.clear()
        self._threads = [
            run_spider_thread(self.cfg, self.sink, self.stats, self.stop),
            threading.Thread(target=self._writer_loop, name="db-writer", daemon=True),
            MetadataWorker(self.storage, self.cfg, self.stats, self.stop),
            threading.Thread(target=self._stats_loop, name="stats", daemon=True),
        ]
        for t in self._threads:
            t.start()

    def stop_and_join(self, timeout: float = 8.0) -> None:
        self.stop.set()
        deadline = time.time() + timeout
        for t in self._threads:
            t.join(max(0.1, deadline - time.time()))

    def _writer_loop(self) -> None:
        """批量入库：削峰 + executemany 提升吞吐。"""
        buf: list[str] = []
        last = time.monotonic()
        while not self.stop.is_set() or not self.sink.empty():
            try:
                buf.append(self.sink.get(timeout=_WRITE_INTERVAL))
            except queue.Empty:
                pass
            now = time.monotonic()
            if buf and (len(buf) >= _WRITE_BATCH or now - last >= _WRITE_INTERVAL):
                self.storage.upsert_dht(buf)
                self.stats["db_inserted"] = self.stats.get("db_inserted", 0) + len(buf)
                buf = []
                last = now

    def _stats_loop(self) -> None:
        tick = 0
        while not self.stop.is_set():
            snap = dict(self.stats)
            snap["uptime"] = int(time.time() - snap.pop("started_at", time.time()))
            if tick % 5 == 0:  # 每 10s 才查一次库计数，降低 IO
                snap.update(self.storage.counts())
            else:
                snap["total"] = None  # UI 端沿用上次值
            try:
                config.STATS_PATH.write_text(
                    json.dumps(snap, ensure_ascii=False), encoding="utf-8"
                )
            except OSError:
                pass
            tick += 1
            time.sleep(_STATS_INTERVAL)
