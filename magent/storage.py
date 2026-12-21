"""SQLite/FTS5 存储层：每线程独立连接（WAL），DB 即任务队列。"""
from __future__ import annotations

import re
import sqlite3
import threading
import time
from pathlib import Path

_EXT_RE = re.compile(r"\.([A-Za-z0-9]{1,8})$")
MAX_FILE_ROWS = 1000  # 每个种子最多入库的文件行数
_PENDING_BUCKETS = 8  # K-2: pending() 轮转分桶数，见该函数注释

TYPE_FILTERS = {
    "video": ("mp4", "mkv", "avi", "rmvb", "wmv", "flv", "mov", "ts", "m2ts", "iso", "mpg", "webm"),
    "audio": ("mp3", "flac", "ape", "wav", "aac", "ogg", "m4a", "wma"),
    "doc": ("pdf", "epub", "mobi", "doc", "docx", "txt", "azw3", "djvu", "chm"),
    "software": ("exe", "msi", "apk", "dmg", "pkg", "deb", "rpm", "appimage"),
    "archive": ("zip", "rar", "7z", "tar", "gz", "bz2", "xz", "iso"),
}

_SCHEMA_BASE = """
CREATE TABLE IF NOT EXISTS torrent(
    id INTEGER PRIMARY KEY,
    infohash TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL DEFAULT '',
    total_size INTEGER NOT NULL DEFAULT 0,
    file_count INTEGER NOT NULL DEFAULT 0,
    ext TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'dht',
    seeders INTEGER,
    added INTEGER,
    attempts INTEGER NOT NULL DEFAULT 0,
    discovered_at INTEGER NOT NULL,
    metadata_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_torrent_pending
    ON torrent(metadata_at, attempts) WHERE metadata_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_torrent_disc ON torrent(discovered_at);
CREATE INDEX IF NOT EXISTS idx_torrent_ext ON torrent(ext);
CREATE TABLE IF NOT EXISTS file(
    id INTEGER PRIMARY KEY,
    torrent_id INTEGER NOT NULL REFERENCES torrent(id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    size INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_file_torrent ON file(torrent_id);
CREATE TABLE IF NOT EXISTS search_history(
    query TEXT PRIMARY KEY, ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS favorite(
    torrent_id INTEGER PRIMARY KEY REFERENCES torrent(id) ON DELETE CASCADE,
    ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS visited(
    infohash TEXT PRIMARY KEY,
    ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS watchlist(
    keyword TEXT PRIMARY KEY,
    created_at INTEGER NOT NULL,
    last_notified_at INTEGER NOT NULL DEFAULT 0,
    hits INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS article(
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL DEFAULT '',
    fetched_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS download_task(
    id INTEGER PRIMARY KEY,
    infohash TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    save_path TEXT NOT NULL,
    total_size INTEGER NOT NULL DEFAULT 0,
    downloaded INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'queued',
    seed_after_done INTEGER NOT NULL DEFAULT 0,
    error_msg TEXT NOT NULL DEFAULT '',
    added_at INTEGER NOT NULL,
    completed_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_download_task_state ON download_task(state);
"""


class Storage:
    """线程安全的本地存储；数据库同时充当元数据抓取的任务队列。"""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self.fts_mode = self._detect_fts_mode()
        self._init_schema()
        self._pending_bucket = 0            # K-2: pending() 轮转分桶游标
        self._pending_lock = threading.Lock()

    # ---------- 连接管理 ----------

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=5)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            self._local.conn = conn
        return conn

    def _detect_fts_mode(self) -> str | None:
        conn = sqlite3.connect(":memory:")
        for mode in ("trigram", "unicode61"):
            try:
                conn.execute(
                    f"CREATE VIRTUAL TABLE t USING fts5(x, tokenize='{mode}')"
                )
                return mode
            except sqlite3.OperationalError:
                continue
        return None

    @staticmethod
    def _migrate(c: sqlite3.Connection) -> None:
        """老库补列（seeders/added 是后加的字段），保证升级不丢历史数据。"""
        cols = {row[1] for row in c.execute("PRAGMA table_info(torrent)")}
        for name, decl in (("seeders", "INTEGER"), ("added", "INTEGER")):
            if name not in cols:
                c.execute(f"ALTER TABLE torrent ADD COLUMN {name} {decl}")
        c.execute("CREATE INDEX IF NOT EXISTS idx_torrent_seeders ON torrent(seeders)")
        c.commit()

    def _init_schema(self) -> None:
        c = self._conn()
        c.executescript(_SCHEMA_BASE)
        self._migrate(c)
        if self.fts_mode:
            c.executescript(
                f"""
                CREATE VIRTUAL TABLE IF NOT EXISTS torrent_fts
                    USING fts5(name, content='torrent', content_rowid='id',
                               tokenize='{self.fts_mode}');
                CREATE TRIGGER IF NOT EXISTS torrent_fts_ai AFTER INSERT ON torrent BEGIN
                    INSERT INTO torrent_fts(rowid, name) VALUES (new.id, new.name); END;
                CREATE TRIGGER IF NOT EXISTS torrent_fts_au AFTER UPDATE OF name ON torrent BEGIN
                    INSERT INTO torrent_fts(torrent_fts, rowid, name)
                        VALUES ('delete', old.id, old.name);
                    INSERT INTO torrent_fts(rowid, name) VALUES (new.id, new.name); END;
                CREATE TRIGGER IF NOT EXISTS torrent_fts_ad AFTER DELETE ON torrent BEGIN
                    INSERT INTO torrent_fts(torrent_fts, rowid, name)
                        VALUES ('delete', old.id, old.name); END;
                """
            )
        c.commit()

    # ---------- 写入 ----------

    def upsert_dht(self, infohashes: list[str]) -> int:
        """爬虫发现的 infohash 批量入库（INSERT OR IGNORE 去重）。返回新增行数。"""
        if not infohashes:
            return 0
        now = int(time.time())
        c = self._conn()
        cur = c.executemany(
            "INSERT OR IGNORE INTO torrent(infohash, source, discovered_at)"
            " VALUES(?, 'dht', ?)",
            [(ih, now) for ih in infohashes],
        )
        c.commit()
        # rowcount 基于 sqlite3_changes，不含 FTS 触发器副作用
        return cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0

    def upsert_magnet(self, infohash: str, dn: str | None, xl: int | None) -> bool:
        """手工导入磁力链接；dn 作为无元数据时的显示名兜底。返回是否新增。"""
        c = self._conn()
        now = int(time.time())
        ins = c.execute(
            "INSERT OR IGNORE INTO torrent(infohash, source, discovered_at)"
            " VALUES(?, 'manual', ?)",
            (infohash, now),
        )
        inserted = ins.rowcount == 1
        if dn or xl:
            c.execute(
                "UPDATE torrent SET"
                " name = CASE WHEN name = '' THEN COALESCE(?, name) ELSE name END,"
                " total_size = CASE WHEN total_size = 0 THEN COALESCE(?, total_size)"
                " ELSE total_size END"
                " WHERE infohash = ?",
                (dn or "", xl or 0, infohash),
            )
        c.commit()
        return inserted

    def save_metadata(self, infohash: str, name: str, total_size: int, files: list) -> None:
        """元数据抓取成功：写名称/大小/文件清单。行不存在时先建行（容忍竞态）。"""
        c = self._conn()
        now = int(time.time())
        c.execute(
            "INSERT OR IGNORE INTO torrent(infohash, source, discovered_at)"
            " VALUES(?, 'dht', ?)",
            (infohash, now),
        )
        c.execute(
            "UPDATE torrent SET name=?, total_size=?, file_count=?, ext=?, metadata_at=?"
            " WHERE infohash=?",
            (name, total_size, len(files), _ext_of(name), now, infohash),
        )
        row = c.execute(
            "SELECT id FROM torrent WHERE infohash=?", (infohash,)
        ).fetchone()
        if row and files:
            c.execute("DELETE FROM file WHERE torrent_id=?", (row["id"],))
            c.executemany(
                "INSERT INTO file(torrent_id, path, size) VALUES(?,?,?)",
                [(row["id"], p, s) for p, s in files[:MAX_FILE_ROWS]],
            )
        c.commit()

    def upsert_web(self, results: list) -> None:
        """网络搜索源结果入库：有名称即视为已完成 enrich，不再进元数据抓取队列。"""
        c = self._conn()
        now = int(time.time())
        for r in results:
            ih = r.get("infohash") or ""
            if len(ih) != 40:
                continue
            name = (r.get("name") or "").strip()
            size = int(r.get("total_size") or 0)
            src = r.get("source") or "web"
            seeders = r.get("seeders")
            added = r.get("added")
            c.execute(
                "INSERT OR IGNORE INTO torrent(infohash, source, discovered_at)"
                " VALUES(?, ?, ?)",
                (ih, src, added or now),
            )
            c.execute(
                "UPDATE torrent SET"
                " name = CASE WHEN name = '' THEN ? ELSE name END,"
                " total_size = CASE WHEN total_size = 0 THEN ? ELSE total_size END,"
                " ext = CASE WHEN ext = '' THEN ? ELSE ext END,"
                " seeders = COALESCE(?, seeders),"   # 新数据优先，缺失时保留旧值
                " added = COALESCE(?, added),"
                " metadata_at = COALESCE(metadata_at, ?)"
                " WHERE infohash = ?",
                (name, size, _ext_of(name), seeders, added,
                 now if name else None, ih),
            )
        c.commit()

    def bump_attempts(self, infohash: str) -> None:
        c = self._conn()
        c.execute("UPDATE torrent SET attempts = attempts + 1 WHERE infohash=?", (infohash,))
        c.commit()

    # ---------- 队列与查询 ----------

    def pending(self, limit: int, max_attempts: int, exclude: set) -> list[str]:
        """待抓取元数据的 infohash；exclude 为本 worker 在途集合。

        K-2：原 `ORDER BY attempts, RANDOM()` 需要 SQLite 对全部满足
        WHERE 条件的行计算随机数再整体排序——候选行一多（几千/几万条）
        就是无法走 idx_torrent_pending 索引省掉排序的全表级开销，库涨大
        后会明显变慢。
        改为“轮转分桶”：用 `id % _PENDING_BUCKETS` 把候选行按插入顺序
        交织切成 N 个桶（同一个桶里的 id 跨越整个历史范围，不是按时间
        聚集的连续区间），每次调用只命中轮转到的一个桶，配合
        `ORDER BY attempts`（索引已覆盖，不需要额外排序步骤）取回结果。
        “打散避免总抓最早插入批次”的语义保留——不同调用命中不同桶，
        拿到的是分布在不同插入批次里的行，而不是每次都固定命中 id
        最小的最早批次。
        权衡：桶内取值仍是确定性的（同一个桶多次命中会拿到同一批候选），
        牺牲了“真·全局随机”的精度，且单次调用只能看到约 1/N 的候选集合——
        对“避免 worker 反复抓同一最早批次”这个场景精度足够，细节见
        V2_BATCH1_CHANGELOG.md。
        """
        c = self._conn()
        with self._pending_lock:
            self._pending_bucket = (self._pending_bucket + 1) % _PENDING_BUCKETS
            bucket = self._pending_bucket
        need = limit + len(exclude)
        rows = c.execute(
            "SELECT infohash FROM torrent"
            " WHERE metadata_at IS NULL AND attempts < ? AND id % ? = ?"
            " ORDER BY attempts LIMIT ?",
            (max_attempts, _PENDING_BUCKETS, bucket, need),
        ).fetchall()
        got = {r["infohash"] for r in rows}
        out = [ih for ih in got if ih not in exclude]
        if len(out) < limit:
            # 候选总量较小时，当前轮转到的桶可能凑不满 limit——回退到不限
            # 分桶的全量扫描补齐，保证"有多少待抓取就返回多少（至多 limit
            # 条）"这个语义不被打破。候选量小时这次额外扫描代价可忽略；
            # 候选量大（分桶优化真正要解决的场景）时第一次查询通常已经
            # 够用，这个分支基本不会触发。
            extra = c.execute(
                "SELECT infohash FROM torrent"
                " WHERE metadata_at IS NULL AND attempts < ?"
                " ORDER BY attempts LIMIT ?",
                (max_attempts, need + len(got)),
            ).fetchall()
            for r in extra:
                ih = r["infohash"]
                if ih in got or ih in exclude:
                    continue
                out.append(ih)
                got.add(ih)
                if len(out) >= limit:
                    break
        return out[:limit]

    def search(
        self,
        query: str = "",
        types: list[str] | None = None,
        min_size: int = 0,
        order: str = "time",
        limit: int = 200,
        offset: int = 0,
    ):
        """关键词/类型/大小过滤搜索。order: time|size|name|rank"""
        exts = _exts_for(types)
        where, params = ["1=1"], []
        join = ""
        tokens = re.findall(r"\S+", query.strip()) if query else []
        # trigram 索引匹配不了 <3 字的词元（实测 2 字查询恒 0 命中），
        # 长词元走 FTS、短词元拆出来走 LIKE，避免混合查询被拖成 0 结果；
        # unicode61 模式保持原逻辑（整句长度 ≥3 才进 FTS）
        fts_tokens: list[str] = []
        if self.fts_mode == "trigram":
            fts_tokens = [t for t in tokens if len(t) >= 3]
        elif self.fts_mode and len(query.strip()) >= 3:
            fts_tokens = tokens
        short_tokens = [t for t in tokens if len(t) < 3] \
            if self.fts_mode == "trigram" else []
        use_fts = bool(fts_tokens)

        if query:
            if use_fts:
                join = " JOIN torrent_fts f ON f.rowid = t.id"
                where.append("torrent_fts MATCH ?")
                params.append(_fts_expr(" ".join(fts_tokens)))
            for t in short_tokens:  # AND 语义：每个短词元都必须是名称子串
                where.append("t.name LIKE ?")
                params.append(f"%{t}%")
            if not use_fts and not short_tokens:
                where.append("t.name LIKE ?")
                params.append(f"%{query.strip()}%")
        if exts:
            where.append(f"t.ext IN ({','.join('?' * len(exts))})")
            params.extend(exts)
        if min_size > 0:
            where.append("t.total_size >= ?")
            params.append(min_size)

        order_sql = {
            "size": "t.total_size DESC",
            "name": "t.name COLLATE NOCASE ASC",
            "seeders": "COALESCE(t.seeders, -1) DESC",   # 热度（无数据排最后）
            "added": "COALESCE(t.added, t.discovered_at) DESC",
            "rank": "rank" if use_fts else "t.discovered_at DESC",
            "time": "t.discovered_at DESC",
        }.get(order, "t.discovered_at DESC")

        sql = (
            f"SELECT t.*{' , rank' if use_fts else ''} FROM torrent t{join}"
            f" WHERE {' AND '.join(where)} ORDER BY {order_sql} LIMIT ? OFFSET ?"
        )
        c = self._conn()
        rows = c.execute(sql, (*params, limit, offset)).fetchall()

        count_sql = f"SELECT COUNT(*) n FROM torrent t{join} WHERE {' AND '.join(where)}"
        total = c.execute(count_sql, params).fetchone()["n"]
        return rows, total

    # ---------- 收藏 / 历史 / 统计 ----------

    def add_history(self, query: str) -> None:
        if query.strip():
            self._conn().execute(
                "INSERT INTO search_history(query, ts) VALUES(?,?)"
                " ON CONFLICT(query) DO UPDATE SET ts=excluded.ts",
                (query.strip(), int(time.time())),
            )
            self._conn().commit()

    def clear_history(self) -> None:
        c = self._conn()
        c.execute("DELETE FROM search_history")
        c.commit()

    def get_history(self, limit: int = 30):
        return self._conn().execute(
            "SELECT query, ts FROM search_history ORDER BY ts DESC LIMIT ?", (limit,)
        ).fetchall()

    # ---------- 监控任务（v3.0 P0） ----------

    def add_watch(self, keyword: str) -> bool:
        kw = (keyword or "").strip()
        if not kw:
            return False
        c = self._conn()
        cur = c.execute(
            "INSERT OR IGNORE INTO watchlist(keyword, created_at) VALUES(?,?)",
            (kw, int(time.time())))
        c.commit()
        return cur.rowcount > 0

    def remove_watch(self, keyword: str) -> None:
        self._conn().execute("DELETE FROM watchlist WHERE keyword=?",
                             ((keyword or "").strip(),))
        self._conn().commit()

    def get_watches(self):
        return self._conn().execute(
            "SELECT keyword, created_at, last_notified_at, hits"
            " FROM watchlist ORDER BY created_at DESC").fetchall()

    def mark_watch_notified(self, keyword: str, hits: int) -> None:
        self._conn().execute(
            "UPDATE watchlist SET last_notified_at=?, hits=hits+? WHERE keyword=?",
            (int(time.time()), hits, keyword))
        self._conn().commit()

    # ---------- 离线文章（v3.0 阶段4） ----------

    def save_article(self, art: dict) -> None:
        c = self._conn()
        c.execute(
            "INSERT INTO article(url, title, text, content_hash, fetched_at)"
            " VALUES(?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET"
            " title=excluded.title, text=excluded.text,"
            " content_hash=excluded.content_hash, fetched_at=excluded.fetched_at",
            (art["url"], art.get("title", ""), art.get("text", ""),
             art.get("content_hash", ""), art.get("fetched_at", int(time.time()))))
        c.commit()

    def get_article(self, url: str):
        return self._conn().execute(
            "SELECT * FROM article WHERE url=?", (url,)).fetchone()

    def search_articles(self, query: str, limit: int = 50) -> list:
        like = f"%{query.strip()}%"
        return self._conn().execute(
            "SELECT id, url, title, fetched_at FROM article"
            " WHERE title LIKE ? OR text LIKE ?"
            " ORDER BY fetched_at DESC LIMIT ?", (like, like, limit)).fetchall()

    # ---------- 已点击（看过）的结果 ----------

    def mark_visited(self, infohash: str) -> None:
        if not infohash:
            return
        c = self._conn()
        c.execute("INSERT OR REPLACE INTO visited(infohash, ts) VALUES(?, ?)",
                  (infohash, int(time.time())))
        c.commit()

    def visited_set(self) -> set:
        """全部已点击的 infohash 集合（跨重启保留）。"""
        return {r[0] for r in self._conn().execute("SELECT infohash FROM visited")}


    def set_favorite(self, infohash: str, on: bool) -> None:
        c = self._conn()
        row = c.execute("SELECT id FROM torrent WHERE infohash=?", (infohash,)).fetchone()
        if row:
            if on:
                c.execute("INSERT OR IGNORE INTO favorite(torrent_id, ts) VALUES(?,?)",
                          (row["id"], int(time.time())))
            else:
                c.execute("DELETE FROM favorite WHERE torrent_id=?", (row["id"],))
            c.commit()

    def counts(self) -> dict:
        c = self._conn()
        total = c.execute("SELECT COUNT(*) n FROM torrent").fetchone()["n"]
        named = c.execute(
            "SELECT COUNT(*) n FROM torrent WHERE name != ''"
        ).fetchone()["n"]
        favs = c.execute("SELECT COUNT(*) n FROM favorite").fetchone()["n"]
        return {"total": total, "named": named, "favorites": favs}

    def files(self, infohash: str, limit: int = 200) -> list:
        """种子内文件清单 [(path, size)]；仅 DHT 元数据抓取过的条目才有。"""
        return [(r["path"], r["size"]) for r in self._conn().execute(
            "SELECT f.path, f.size FROM file f JOIN torrent t ON t.id = f.torrent_id"
            " WHERE t.infohash=? ORDER BY f.size DESC LIMIT ?", (infohash, limit))]

    def favorite_set(self) -> set:
        """全部已收藏的 infohash（用于结果表 ★ 标记）。"""
        return {r[0] for r in self._conn().execute(
            "SELECT t.infohash FROM favorite f JOIN torrent t ON t.id = f.torrent_id")}

    def favorites(self, limit: int = 5000):
        """收藏夹：按收藏时间倒序。"""
        return self._conn().execute(
            "SELECT t.* FROM favorite f JOIN torrent t ON t.id = f.torrent_id"
            " ORDER BY f.ts DESC LIMIT ?", (limit,)).fetchall()

    # ---------- 下载任务队列（v2.0 内置下载器，风格对齐上面的 torrent 队列） ----------

    def add_download_task(self, infohash: str, name: str, save_path,
                          seed_after_done: bool = False) -> int:
        """新增一条下载任务，初始状态 queued。返回新任务 id。"""
        c = self._conn()
        now = int(time.time())
        cur = c.execute(
            "INSERT INTO download_task(infohash, name, save_path, state,"
            " seed_after_done, added_at) VALUES(?,?,?,?,?,?)",
            (infohash, name or "", str(save_path), "queued",
             1 if seed_after_done else 0, now),
        )
        c.commit()
        return int(cur.lastrowid)

    def list_download_tasks(self) -> list:
        """全部下载任务（已被删除的任务直接物理删行，这里不会再出现）。"""
        return self._conn().execute(
            "SELECT * FROM download_task ORDER BY id"
        ).fetchall()

    def get_download_task(self, task_id: int) -> dict | None:
        row = self._conn().execute(
            "SELECT * FROM download_task WHERE id=?", (task_id,)
        ).fetchone()
        return dict(row) if row else None

    def set_download_state(self, task_id: int, state: str) -> None:
        c = self._conn()
        if state == "completed":
            c.execute(
                "UPDATE download_task SET state=?, completed_at=? WHERE id=?",
                (state, int(time.time()), task_id),
            )
        else:
            c.execute("UPDATE download_task SET state=? WHERE id=?", (state, task_id))
        c.commit()

    def set_download_error(self, task_id: int, msg: str) -> None:
        """下载期错误（磁盘满/无写权限/路径非法等）要能呈现给用户，不能静默失败。"""
        c = self._conn()
        c.execute(
            "UPDATE download_task SET state='error', error_msg=? WHERE id=?",
            ((msg or "")[:500], task_id),
        )
        c.commit()

    def update_download_progress_batch(self, items: list) -> None:
        """批量落库下载进度：items 为 [(task_id, downloaded, total_size), ...]。

        瞬时速度（下载/上传速率）刻意不落库，只保留在 DownloadWorker 的内存态
        供 UI 轮询展示——参照 RESEARCH_v2_builtin_downloader.md §1.5 的建议，
        避免每次 state_update_alert 都写盘。
        """
        if not items:
            return
        c = self._conn()
        c.executemany(
            "UPDATE download_task SET downloaded=?, total_size=? WHERE id=?",
            [(downloaded, total_size, task_id)
             for task_id, downloaded, total_size in items],
        )
        c.commit()

    def delete_download_task(self, task_id: int) -> None:
        c = self._conn()
        c.execute("DELETE FROM download_task WHERE id=?", (task_id,))
        c.commit()


def _ext_of(name: str) -> str:
    m = _EXT_RE.search(name or "")
    return m.group(1).lower() if m else ""


def _exts_for(types: list[str] | None) -> list[str]:
    if not types:
        return []
    out = []
    for t in types:
        out.extend(TYPE_FILTERS.get(t, ()))
    return out


def _fts_expr(query: str) -> str:
    """构造 FTS5 查询：词组加引号 + 前缀通配，杜绝注入语法。"""
    words = re.findall(r"\S+", query.strip())
    return " ".join(f'"{w.replace(chr(34), "")}"*' for w in words)
