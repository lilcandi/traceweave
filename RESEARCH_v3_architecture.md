# 蛛丝马迹 / Traceweave v3 架构升级调研报告

> 目标：把 MagnetSearch 从“磁力搜索聚合器”升级为“互联网的蜘蛛网”——广泛、深度、多维度地搜索、挖掘资料/信息/网站/磁力链接等。本报告是 v3.0 架构改造的实施依据。
>
> 调研依据：`I:/orcabot/magent/angelfish/magent/sources/`（16 个已注册磁力源适配器）、`I:/orcabot/magent/angelfish/magent/storage.py`、`I:/orcabot/magent/angelfish/magent/dht/spider.py`、`I:/orcabot/magent/angelfish/magent/ed2k.py`、`I:/orcabot/magent/angelfish/magent/javdb.py`、`I:/orcabot/magent/angelfish/magent/subs.py`、`I:/orcabot/magent/angelfish/magent/downloader.py`、`I:/orcabot/magent/angelfish/magent/ui/main_window.py`、`I:/orcabot/magent/angelfish/TECH_DESIGN.md`、`I:/orcabot/magent/angelfish/RESEARCH_v2_btsou_howitworks.md`。

---

## 0. 现状盘点：升级的起点与约束

### 0.1 现有架构一句话总结

单进程 PySide6 桌面应用；UI 进程内直接启停 `Pipeline`（DHT Spider 线程 + DbWriter 线程 + MetadataWorker 线程 + stats 线程）；SQLite（WAL、每线程独立连接）既是存储又是元数据抓取任务队列；网络搜索由 `sources/` 的 `SearchSource` 适配器经 UI 的 `ThreadPoolExecutor` 并发调用，结果经信号回主线程 `upsert_web` 入库；ED2K/JavDB/字幕是三个独立窗口/模块，结果不入库；下载器是第二个独立 libtorrent session，任务存 `download_task` 表。

### 0.2 与 v3 相关的关键事实（逐项来自代码）

| 子系统 | 现状 | 对 v3 的影响 |
|---|---|---|
| `magent/sources/base.py` | `SearchResult(dict)` 字段固定为 `infohash/name/total_size/seeders/added/source`；`SearchSource.search(query, timeout) -> list` 返回磁力结果；带 `_http_get/http_get_bytes`（UA、gzip、编码嗅探、代理自动降级、网络错误线程标记）、`probe()` 健康检查、`search_more()` 翻页、`race_mirrors()`。 | HTTP 工具是现成的公共资产，应保留并复用；结果模型需要从“磁力专用”扩成“通用资源”。 |
| `magent/sources/__init__.py` | `SOURCES` 注册 16 个源（Apibay/Wuji/Heima/TorrentsCsv/AnimeGarden/AnimeTosho/Eztv/Nyaa/Dmhy/Bitsearch/Solid/Knaben/Yts/Btsow/Btmovi/Heimacili）；`select()` 按配置/代理过滤；`need_proxy` 源无代理时从“全部源”聚合中排除。 | 注册/筛选机制可平滑扩展为“按 kind 过滤的资源源注册表”。 |
| `magent/storage.py` | `torrent(id, infohash UNIQUE, name, total_size, file_count, ext, source, seeders, added, attempts, discovered_at, metadata_at)`；`file` 子表；`search_history/favorite/visited/download_task`；FTS5 外部内容表 `torrent_fts`（运行时探测 trigram→unicode61→LIKE 降级）；`pending()` 用 `id % 8` 分桶 + `ORDER BY attempts` 当元数据任务队列；`_migrate()` 用 `ALTER TABLE ... ADD COLUMN` 补 seeders/added，并有“老库缺列时建索引导致启动失败”的真实事故记录（`tests/test_storage.py::test_migration_on_legacy_db_without_seeders`）。 | 迁移必须“只增不删、只补不改”，且**任何索引都必须在补列之后创建**；老用户数据一行都不能丢。 |
| `magent/dht/spider.py` | 单线程阻塞 socket + select；被动采集 `get_peers/announce_peer` 的 infohash + 主动 `find_node` + BEP-51 `sample_infohashes`（60s 一轮、4 目标、600s 退避）；路由表 4096 LRU，JSON 持久化到 `data/routing_table.json`；`_seen` 上限 20 万；`_harvest()` 只把 40 位 hex infohash 送进 `sink: Queue`。 | DHT 节点本身目前**不入 DB**，是“关联图谱”最明显的空白；但 infohash 可从 `discovered_via` 边关联到源节点。 |
| `magent/ed2k.py` | 直连 eD2K 服务器搜 16 字节 hash + 文件名/大小/sources；`has_ed2k_handler()` 转交外部客户端；有独立 UI `Ed2kWindow`；结果不入库。 | 典型的“第二种资源类型”，适合作为统一模型的首个非 torrent 验证案例。 |
| `magent/javdb.py` | 番号搜索/热榜/新片/详情；详情含封面、 magnets、预览图、评论；`detail_via_session()` 走 Playwright 登录态；结果只在窗口内展示。 | 天然是“网页 ↔ 磁力 ↔ 图片/评论”的多维关联源，是图谱的绝佳试点。 |
| `magent/subs.py` | 三个字幕源（SubHD/assrt/SubtitleCat）复用 `SearchSource._http_get`，`SubtitleResult(dict)` 含 `site/title/lang/detail/srt`；`search_all()` 串行聚合；`open_subs()` 用选中磁力标题去搜。 | “字幕关联到磁力/文章”的入口已存在，只是没持久化。 |
| `magent/ui/main_window.py` | `_web_search()` 在 `_call_bounded()` 新建线程里跑单源；`_pool` 并发；`_src_cooldown` 源级冷却；token 作废过期搜索；本地库结果 + 网络结果按 infohash 去重合并；`upsert_web` 入库；JavDB/ED2K/字幕是三个独立模态窗口；`toggle_crawler()` 在 UI 进程内 new Pipeline。 | 搜索编排目前硬编码在 UI 层，v3 要下沉成“采集调度服务”，UI 只发起任务、订阅结果。 |
| `magent/downloader.py` | 真实下载独立 session（不与 metadata 共用），`download_task` 表持久化 queued/downloading/paused/completed/error；进度不落库只内存。 | 是“任务状态持久化”的现成范式，调度器可沿用；下载任务应通过 `resource_id` 关联到统一资源。 |
| `TECH_DESIGN.md` | 明确“DB 即队列”“不用 asyncio（Windows Proactor 下 UDP 限速失效）”“UI 与爬虫同进程三线程（子进程隔离评估后暂不做）”。 | v3 调度框架必须继续遵守：**不用 asyncio、不引入 Celery/Ray、DB 即队列、线程模型可预测**。 |
| `RESEARCH_v2_btsou_howitworks.md` | 结论：同类产品的搜索体验几乎都来自“中心索引库 + 多资源库聚合”；BTSOU 公开资料支持“多资源库聚合客户端”，网站类自述“DHT 爬虫 + 中心索引 + FTS”；建议借鉴“持续 DHT 采集 + 规则包 + 多源聚合”，不应照搬营销叙事。 | v3 的统一资源库 + 关联图谱正是“本地中心索引”的延伸；规则包（源配置 JSON）可作为后续低风险增强。 |

### 0.3 命名与兼容边界

- 代码包名 `magent`、数据库文件 `data/magnet.db`、配置目录 `%LOCALAPPDATA%\magent` 在 v3.0 **保持不变**（改名“蛛丝马迹 / Traceweave”只改产品名、UI 文案、打包元数据）；物理迁移 DB 文件风险和收益不成比例，留在后续阶段讨论。
- 现有 `torrent` 表、`SearchResult`、全部 16 个适配器、UI 的搜索/收藏/历史/下载体验必须在 v3.0 全程可用；任何新模型都以“兼容视图/适配层”形式叠加。

---

## 1. 重新抽象核心数据模型

### 1.1 设计原则

1. **一张主表存所有“被发现的互联网资源”**：`resource(id, kind, ...)`；torrent 只是 `kind='magnet'` 的一种资源，现有 torrent 行通过 1:1 影子行接入，不是数据搬迁。
2. **统一 FTS5 外部内容索引**：一个 `resource_fts` 覆盖 `title + summary + url + tags_text`，替代仅索引 `torrent.name` 的 `torrent_fts`；旧 `torrent_fts` 保留不删（兼容老代码/老测试）。
3. **类型特有字段进 `metadata_json`**：不搞 20 张稀疏表；需要结构化查询的少量字段（infohash、ed2k hash、大小、语言、时间）用生成列/独立列或 `resource_kv` 边表承载。
4. **同样的资源不同来源 = 多行 resource + 一个 `content_hash` 归并键**（或 `same_as` 边）；来源信息是一等公民，不丢来源。
5. **只增不删**：`CREATE TABLE IF NOT EXISTS` + `ALTER TABLE ADD COLUMN` + 回填 + 建索引（严格在补列之后）——吸取 `test_storage.py` 记录的事故教训。

### 1.2 `kind` 枚举（开放集合，字符串约束在 Python 层）

| kind | 含义 | 典型来源 | 关键 metadata 字段 |
|---|---|---|---|
| `magnet` | 磁力链接 / BT 种子 | dht / apibay / nyaa / … | `infohash`, `total_size`, `file_count`, `seeders` |
| `ed2k` | eD2K 文件链接 | ed2k 服务器 | `hash`(16B hex), `sources`, `size` |
| `web_page` | 网页/文章/详情页 | javdb、普通站点抓取 | `site`, `published_at`, `author`, `summary` |
| `site` | 网站/站点根 | 用户收藏、站点发现 | `homepage`, `rss`, `crawl_policy` |
| `subtitle` | 字幕资源 | subhd/assrt/subtitlecat | `lang`, `detail_url`, `srt_url` |
| `dht_node` | DHT 节点 | spider（尚未入库） | `node_id`, `ip`, `port`, `last_seen` |
| `search_result` | 一次搜索的快照/命中 | 任意源（可选） | `query`, `rank`, `engine` |
| `query` | 用户查询本身（可选） | 搜索历史现代化 | `text`, `hit_count` |
| `file` | 种子内文件/附件（可选） | BEP-9 文件清单 | `path`, `size`, `parent_resource_id` |

> 取舍：`file` 继续保留老 `file` 表（v3.0 不迁），只在元数据里写 `file_count`；`query`/`search_result` 是否建行取决于是否要做“搜索历史图谱”，v3.0 先仅写 `search_history`，留扩展位。

### 1.3 SQLite 表结构（v3 新建，不修改老表）

```sql
-- 资源主表：一个资源 = 一种 kind 的一个实体（同一实体多来源是多个 resource + same_as 边）
CREATE TABLE IF NOT EXISTS resource(
    id              INTEGER PRIMARY KEY,
    kind            TEXT    NOT NULL DEFAULT 'web_page',
    title           TEXT    NOT NULL DEFAULT '',
    url             TEXT    NOT NULL DEFAULT '',       -- magnet:/ed2k:/http(s):// 统一存放
    source          TEXT    NOT NULL DEFAULT '',       -- 适配器 id / 'dht' / 'manual'
    native_id       TEXT    NOT NULL DEFAULT '',       -- 源内唯一键：infohash / ed2k hash / 文章 id
    content_hash    TEXT    NOT NULL DEFAULT '',       -- 跨源归并键（见 1.5）
    summary         TEXT    NOT NULL DEFAULT '',       -- 摘要/描述，进 FTS
    tags_text       TEXT    NOT NULL DEFAULT '',       -- 空格分隔 tag，进 FTS
    metadata_json   TEXT    NOT NULL DEFAULT '{}',     -- kind 特有字段（JSON）
    discovered_at   INTEGER NOT NULL,                  -- 首次发现（Unix 秒）
    updated_at      INTEGER NOT NULL,                  -- 最近一次信息更新/复现
    last_seen_at    INTEGER,                           -- 最近一次被“看到”（DHT 复现/健康检查）
    freshness_at    INTEGER,                           -- 源声明的发布时间（site added/pubDate）
    quality         INTEGER NOT NULL DEFAULT 0,        -- -1 低质/失效, 0 未知, 1..100 可信度
    state           TEXT    NOT NULL DEFAULT 'active', -- active|archived|dead|pending
    ref_count       INTEGER NOT NULL DEFAULT 0,        -- 被边引用次数，用于图谱排序/GC
    UNIQUE(source, native_id, kind)
);
CREATE INDEX IF NOT EXISTS idx_resource_kind       ON resource(kind, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_resource_source     ON resource(source, discovered_at DESC);
CREATE INDEX IF NOT EXISTS idx_resource_hash       ON resource(content_hash) WHERE content_hash <> '';
CREATE INDEX IF NOT EXISTS idx_resource_url        ON resource(url) WHERE url <> '';
CREATE INDEX IF NOT EXISTS idx_resource_fresh      ON resource(freshness_at DESC);
CREATE INDEX IF NOT EXISTS idx_resource_native     ON resource(native_id) WHERE native_id <> '';
```

```sql
-- kind 特有字段的“稀疏列”表：避免为 1% 的资源在 resource 上加 30 列
CREATE TABLE IF NOT EXISTS resource_kv(
    resource_id INTEGER NOT NULL REFERENCES resource(id) ON DELETE CASCADE,
    key         TEXT NOT NULL,
    value       TEXT NOT NULL,
    PRIMARY KEY(resource_id, key)
);
CREATE INDEX IF NOT EXISTS idx_resource_kv_lookup ON resource_kv(key, value);
-- 例：('infohash','aabb…'), ('lang','zh'), ('size','123456'), ('node_id','…')
-- 需要按值查时：SELECT r.* FROM resource_kv k JOIN resource r ON r.id=k.resource_id
--              WHERE k.key='infohash' AND k.value=?;
```

```sql
-- 全文索引：外部内容表， trigram/unicode61 运行时探测（沿用 storage._detect_fts_mode 逻辑）
CREATE VIRTUAL TABLE IF NOT EXISTS resource_fts USING fts5(
    title, summary, url, tags_text,
    content='resource', content_rowid='id',
    tokenize='trigram'   -- 运行时按探测结果替换；不支持则整表跳过，LIKE 兜底
);
CREATE TRIGGER IF NOT EXISTS resource_fts_ai AFTER INSERT ON resource BEGIN
    INSERT INTO resource_fts(rowid, title, summary, url, tags_text)
    VALUES (new.id, new.title, new.summary, new.url, new.tags_text); END;
CREATE TRIGGER IF NOT EXISTS resource_fts_au AFTER UPDATE OF title, summary, url, tags_text ON resource BEGIN
    INSERT INTO resource_fts(resource_fts, rowid, title, summary, url, tags_text)
    VALUES ('delete', old.id, old.title, old.summary, old.url, old.tags_text);
    INSERT INTO resource_fts(rowid, title, summary, url, tags_text)
    VALUES (new.id, new.title, new.summary, new.url, new.tags_text); END;
CREATE TRIGGER IF NOT EXISTS resource_fts_ad AFTER DELETE ON resource BEGIN
    INSERT INTO resource_fts(resource_fts, rowid, title, summary, url, tags_text)
    VALUES ('delete', old.id, old.title, old.summary, old.url, old.tags_text); END;
```

```sql
-- 关联边（详见第 4 节）
CREATE TABLE IF NOT EXISTS resource_edge(
    id          INTEGER PRIMARY KEY,
    src_id      INTEGER NOT NULL REFERENCES resource(id) ON DELETE CASCADE,
    dst_id      INTEGER NOT NULL REFERENCES resource(id) ON DELETE CASCADE,
    relation    TEXT NOT NULL,        -- contains|found_on|same_as|subtitle_of|seen_via|derived_from|mentions|downloads
    weight      REAL NOT NULL DEFAULT 1.0,
    evidence    TEXT NOT NULL DEFAULT '',  -- 证据片段/规则名，便于审计
    created_at  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL,
    UNIQUE(src_id, dst_id, relation)
);
CREATE INDEX IF NOT EXISTS edge_src ON resource_edge(src_id, relation);
CREATE INDEX IF NOT EXISTS edge_dst ON resource_edge(dst_id, relation);
```

```sql
-- 资源 ↔ 历史表桥接：收藏/已访问/搜索命中从 infohash 升级为 resource_id（老列保留）
CREATE TABLE IF NOT EXISTS favorite_resource(
    resource_id INTEGER PRIMARY KEY REFERENCES resource(id) ON DELETE CASCADE,
    ts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS visited_resource(
    resource_id INTEGER PRIMARY KEY REFERENCES resource(id) ON DELETE CASCADE,
    ts INTEGER NOT NULL
);
-- download_task 增加 resource_id 列（ALTER，见迁移），老 infohash 列不动
```

```sql
-- 采集游标：订阅/增量抓取的持久化位点（详见第 3 节）
CREATE TABLE IF NOT EXISTS crawl_cursor(
    name        TEXT PRIMARY KEY,     -- 订阅/任务稳定标识
    scope       TEXT NOT NULL DEFAULT '',
    cursor      TEXT NOT NULL DEFAULT '',  -- 页码/时间/RSS lastmod/since 等
    last_run    INTEGER,
    next_run    INTEGER,
    fail_count  INTEGER NOT NULL DEFAULT 0,
    last_error  TEXT NOT NULL DEFAULT '',
    enabled     INTEGER NOT NULL DEFAULT 1
);
```

### 1.4 Python 层统一数据结构（dataclass 骨架）

```python
# magent/models.py  (v3 新增，零第三方依赖)
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

Kind = Literal[
    "magnet", "ed2k", "web_page", "site", "subtitle",
    "dht_node", "search_result", "query", "file",
]

@dataclass(slots=True)
class Resource:
    """统一资源模型。一个 Resource 对应 resource 表一行。"""
    id: int | None = None
    kind: Kind = "web_page"
    title: str = ""
    url: str = ""
    source: str = ""                    # 适配器 id / 'dht' / 'manual'
    native_id: str = ""                 # 源内唯一键
    content_hash: str = ""              # 跨源归并键
    summary: str = ""
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)  # -> metadata_json
    discovered_at: int = 0
    updated_at: int = 0
    last_seen_at: int | None = None
    freshness_at: int | None = None
    quality: int = 0
    state: str = "active"

    def to_row(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "title": self.title, "url": self.url,
            "source": self.source, "native_id": self.native_id,
            "content_hash": self.content_hash, "summary": self.summary,
            "tags_text": " ".join(self.tags),
            "metadata_json": _json_dumps(self.metadata),
            "discovered_at": self.discovered_at or _now(),
            "updated_at": self.updated_at or _now(),
            "last_seen_at": self.last_seen_at, "freshness_at": self.freshness_at,
            "quality": self.quality, "state": self.state,
        }

    @classmethod
    def from_row(cls, row) -> "Resource":
        d = dict(row)
        d["tags"] = (d.pop("tags_text", "") or "").split()
        d["metadata"] = _json_loads(d.pop("metadata_json", "{}"))
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    @property
    def infohash(self) -> str | None:    # 兼容老代码
        return self.metadata.get("infohash") or (self.native_id if self.kind == "magnet" else None)

# 旧 SearchResult 的“天然升级”：保留全部老字段，新增 kind/url/metadata
class ResourceDict(TypedDict, total=False):
    kind: str
    title: str
    url: str
    source: str
    native_id: str
    content_hash: str
    infohash: str           # 兼容键：magnet 专用
    name: str               # 兼容键：老 UI 读它
    total_size: int
    seeders: int | None
    added: int | None
    summary: str
    tags: list[str]
    metadata: dict[str, Any]

# 迁引用：把老 SearchResult 单行无损转成 Resource
def resource_from_legacy(r: dict, source: str = "") -> Resource:
    ih = (r.get("infohash") or "").lower()
    return Resource(
        kind="magnet", title=r.get("name") or "", url=f"magnet:?xt=urn:btih:{ih}" if ih else "",
        source=r.get("source") or source, native_id=ih,
        metadata={k: r[k] for k in ("total_size", "seeders", "added", "file_count", "ext") if r.get(k) is not None},
        freshness_at=r.get("added"), discovered_at=r.get("discovered_at") or _now(),
    )
```

### 1.5 `content_hash` 与去重策略（不过度工程化版）

- `content_hash = sha256(f"{kind}|{canonical_identity}")`，其中 `canonical_identity`：
  - magnet → `infohash`（40 hex）
  - ed2k → `hash`（32 hex）
  - subtitle → `normalized(title) + lang`
  - web_page → `normalized(url)`（去掉 utm/会话参数）
  - dht_node → `node_id hex`
- 同一 `content_hash` 的多来源行**不合并**：`source` 是价值信息（比如 apibay 和 DHT 都发现了同一 infohash，各留一行，用 `same_as` 边连接）；展示层按 `content_hash` 折叠。
- 冲突字段（名称/大小）按 `quality` 与 `updated_at` 取优，写 `metadata_json` 时保留 `*_by_source` 历史（简化版：只保留最新值 + `source` 字段，够用）。

### 1.6 与现有 torrent 表的迁移兼容方案（零数据丢失）

分三步，全部在 `Storage._init_schema()` 内、幂等执行：

**Step 1 — 建新表（不动旧表）**：执行 1.3 的 `resource / resource_kv / resource_fts / resource_edge / crawl_cursor / favorite_resource / visited_resource` DDL；FTS 分词模式沿用 `_detect_fts_mode()` 探测结果动态拼入（无 FTS 支持则跳过 FTS 表与触发器）。

**Step 2 — 回填（一次性、`schema_meta` 打标）**：

```sql
CREATE TABLE IF NOT EXISTS schema_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- 回填影子行：老 torrent 每一行都生成一行 kind='magnet' 的 resource（保留原始 id 映射）
INSERT OR IGNORE INTO resource
    (id, kind, title, url, source, native_id, content_hash, metadata_json,
     discovered_at, updated_at, last_seen_at, freshness_at, quality)
SELECT t.id, 'magnet', t.name,
       CASE WHEN t.infohash <> '' THEN 'magnet:?xt=urn:btih:' || lower(t.infohash) ELSE '' END,
       COALESCE(NULLIF(t.source, ''), 'dht'), lower(t.infohash),
       CASE WHEN t.infohash <> '' THEN 'sha256:magnet|' || lower(t.infohash) ELSE '' END,
       json_object('total_size', t.total_size, 'file_count', t.file_count,
                   'ext', t.ext, 'seeders', t.seeders, 'metadata_at', t.metadata_at,
                   'attempts', t.attempts, 'legacy_torrent_id', t.id),
       t.discovered_at, COALESCE(t.metadata_at, t.discovered_at), NULL, t.added,
       CASE WHEN t.name <> '' THEN 50 ELSE 10 END
FROM torrent t
WHERE NOT EXISTS (SELECT 1 FROM resource r WHERE r.kind='magnet' AND r.native_id=lower(t.infohash));
-- 注意：resource.id 直接复用 torrent.id，保证老 id 与 UI 收藏/下载任务可推导映射；
-- 若未来出现 id 冲突（新资源先插入占用了 id），则采用 resource_map 表兜底（见下）。
INSERT OR IGNORE INTO schema_meta(key, value) VALUES ('v3_resource_backfill', '1');
```

> **id 冲突的处理**：回填必须在“任何新 kind 资源写入之前”执行，且用 `resource.id = torrent.id` 显式插入；回填后 `sqlite_sequence` 由 SQLite 自动抬到 max(id)，新插入不会撞老 id。若老库 `torrent.id` 有大空洞且新建资源已发生（异常中断场景），再建 `resource_map(torrent_id, resource_id)` 表兜底——但正常路径不需要。

**Step 3 — 老表补列（只加列，不删列）**：

```sql
ALTER TABLE torrent ADD COLUMN resource_id INTEGER;  -- 若列不存在才执行（PRAGMA table_info 判断）
ALTER TABLE download_task ADD COLUMN resource_id INTEGER;
INSERT OR IGNORE INTO favorite_resource(resource_id, ts)
    SELECT f.torrent_id, f.ts FROM favorite f
    WHERE EXISTS (SELECT 1 FROM resource r WHERE r.id=f.torrent_id);
INSERT OR IGNORE INTO visited_resource(resource_id, ts)
    SELECT r.id, v.ts FROM visited v JOIN resource r
      ON r.native_id=lower(v.infohash) AND r.kind='magnet';
UPDATE torrent SET resource_id=id WHERE resource_id IS NULL;   -- 回填后一一对应
UPDATE download_task SET resource_id=(
    SELECT r.id FROM resource r WHERE r.kind='magnet' AND r.native_id=lower(download_task.infohash))
    WHERE resource_id IS NULL;
CREATE INDEX IF NOT EXISTS idx_torrent_resource ON torrent(resource_id);   -- 必须在补列之后
```

**双写期（v3.0 核心兼容策略）**：`upsert_dht / upsert_web / save_metadata / upsert_magnet` 内部改为先写老 `torrent`（保持老 UI/测试/CLI 行为完全不变），再调用 `upsert_resource(resource_from_legacy(...))` 写影子行；两个写放在同一个 `BEGIN ... COMMIT` 事务里。查询侧 `Storage.search()` 暂时仍查 `torrent`（零回归），新增 `Storage.search_resources(query, kinds=...)` 查 `resource_fts`；UI 逐步切换到后者。

**回滚预案**：v3 全部新表都是“附加表”，删除 `resource*` 表即可回到 v2 状态；老表/`torrent_fts`/`favorite`/`visited` 在双写期一直是完整可用的真相源。v3.1 稳定后再考虑把真相源切到 `resource`。

### 1.7 迁移验证清单（实施时必须有的测试）

1. **老库启动测试**：用 `tests/test_storage.py::test_migration_on_legacy_db_without_seeders` 同款方式造“只有 torrent 表、无 seeders/added、有一行老数据”的库 → `Storage(path)` 不抛异常 → 老数据仍在 → `resource` 中有对应影子行 → 索引齐全。
2. **双写一致性**：`upsert_web([...])` 后两表计数 +1、`resource.metadata_json.total_size` 与 `torrent.total_size` 一致。
3. **FTS 降级**：无 trigram 的 SQLite 编译时，resource_fts 建表失败被吞掉，`search_resources()` 自动走 LIKE 兜底。
4. **幂等**：连续两次 `Storage(path)` 不重复回填、不报错（`schema_meta` 标记）。
5. **大库回填耗时**：10 万行 torrent 回填 < 5s（单事务 executemany/INSERT-SELECT），UI 启动无感知卡顿；若超过，改成后台任务并显示进度。

---

## 2. 统一搜索/采集框架

### 2.1 目标与边界

- **一个接口表达所有采集**：网页搜索、文章抓取、站点发现、磁力搜索、字幕搜索、DHT 采样、ed2k 搜索。
- **旧适配器不改或少改继续用**：16 个 `SearchSource` 子类一行不改；靠一个 `LegacyMagnetAdapter` 包装器把它们暴露成 `ResourceSource`。
- **不碰 HTTP 工具**：`ResourceSource` 继承 `SearchSource`（或其工具函数），继续用 `_http_get/http_get_bytes/probe/need_proxy` 与代理注入机制。

### 2.2 接口定义（Python 骨架）

```python
# magent/sources/resource_source.py  (v3 新增)
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Iterable, Protocol, runtime_checkable
from .base import SearchSource          # 复用 HTTP/代理/健康检查资产
from ..models import Resource, ResourceDict

@dataclass(slots=True)
class ResourceQuery:
    """统一查询请求：文本 + 过滤 + 预算 + 续爬游标。"""
    text: str = ""                       # 关键词 / URL / 番号 / infohash
    kinds: tuple[str, ...] = ("magnet",) # 期望返回的 kind，空=全部
    limit: int = 50
    timeout: float = 12.0
    since: int | None = None             # 增量：只要此时间之后更新的
    cursor: str = ""                     # 分页/续爬位点（对应 crawl_cursor）
    options: dict[str, Any] = field(default_factory=dict)  # 类型特有参数

@dataclass(slots=True)
class ResourceEnvelope:
    """统一返回：资源 + 续爬信息 + 诊断。"""
    resources: list[ResourceDict] = field(default_factory=list)
    next_cursor: str = ""                # 空=没有更多
    has_more: bool = False
    partial: bool = False                # 超时/失败但有部分结果
    error: str = ""                      # 错误摘要（不抛给 UI）
    stats: dict[str, Any] = field(default_factory=dict)

@runtime_checkable
class ResourceSource(Protocol):
    """所有采集器的统一契约。方法都是同步的——调度器负责放进线程池。"""
    id: str
    name: str
    kinds: tuple[str, ...]               # 该源能产生的 kind
    enabled_by_default: bool
    need_proxy: bool

    def search(self, q: ResourceQuery) -> ResourceEnvelope: ...
    # 可选能力（用 getattr 探测，不强制所有源实现）：
    # def fetch(self, resource: ResourceDict) -> ResourceEnvelope: ...     # 抓详情/正文
    # def discover(self, seed_url: str) -> ResourceEnvelope: ...          # 站点发现
    # def probe(self, timeout=..., proxy=...) -> tuple[bool,str,str]: ...  # 复用 SearchSource.probe
```

**约定**：

- 返回 `ResourceDict`（TypedDict）而非裸 `dict`，`kind` 必填；`magnet` 结果必须同时带 `infohash` 和 `name` 兼容键。
- 网络异常一律转成 `ResourceEnvelope(partial=True, error=...)`，绝不抛到调度器外——沿用现有“单源失败不影响其它源”的纪律。
- `next_cursor` 与 `crawl_cursor` 表配套，订阅任务靠它增量续跑。

### 2.3 旧适配器兼容层（16 个源零改动）

```python
class LegacyMagnetAdapter:
    """把老 SearchSource 包装成 ResourceSource；16 个内置适配器一行不改。"""
    def __init__(self, legacy: SearchSource):
        self.legacy = legacy
        self.id = legacy.id
        self.name = legacy.name
        self.kinds = ("magnet",)
        self.enabled_by_default = legacy.enabled_by_default
        self.need_proxy = legacy.need_proxy

    def search(self, q: ResourceQuery) -> ResourceEnvelope:
        if "magnet" not in q.kinds:
            return ResourceEnvelope()
        # 老 search_more 语义：q.cursor 非空且是数字 → 翻页
        if q.cursor:
            try:
                rows = self.legacy.search_more(q.text, page=int(q.cursor), timeout=q.timeout)
            except Exception as e:
                return ResourceEnvelope(error=str(e), partial=True)
            cur = str(int(q.cursor) + 1)
        else:
            try:
                rows = self.legacy.search(q.text, timeout=q.timeout)
            except Exception as e:
                return ResourceEnvelope(error=str(e), partial=True)
            cur = str(self.legacy.initial_pages + 1) if self.legacy.supports_more else ""
        out: list[ResourceDict] = []
        for r in rows[:q.limit]:
            ih = (r.get("infohash") or "").lower()
            out.append({
                "kind": "magnet", "title": r.get("name") or "", "name": r.get("name") or "",
                "url": f"magnet:?xt=urn:btih:{ih}" if ih else "",
                "source": self.id, "native_id": ih,
                "infohash": ih, "total_size": r.get("total_size") or 0,
                "seeders": r.get("seeders"), "added": r.get("added"),
                "tags": [], "metadata": {k: v for k, v in r.items()
                                         if k not in ("name", "infohash", "total_size", "seeders", "added", "source")},
            })
        return ResourceEnvelope(resources=out, next_cursor=cur,
                                 has_more=bool(cur) and self.legacy.more_rounds > 0)
```

**新源直接实现 `ResourceSource` 的例子**：

```python
class SubtitleResourceSource(ResourceSource):
    """字幕搜索：把现有 subs.py 的 SubtitleResult 映射成统一资源。"""
    id, name, kinds = "subtitles", "字幕聚合", ("subtitle",)
    enabled_by_default, need_proxy = True, False

    def search(self, q: ResourceQuery) -> ResourceEnvelope:
        from .. import subs                      # 复用现有三站聚合
        rows = subs.search_all(q.text, timeout=q.timeout)[:q.limit]
        return ResourceEnvelope(resources=[{
            "kind": "subtitle", "title": r["title"], "url": r["detail"],
            "source": r["site"], "native_id": r["detail"],
            "metadata": {"lang": r.get("lang", ""), "srt": r.get("srt")},
            "tags": [r.get("lang", "")] if r.get("lang") else [],
        } for r in rows])

class WebPageResourceSource(ResourceSource):
    """通用网页抓取：一个 URL → 一篇 web_page 资源（正文进 summary）。"""
    id, name, kinds = "web_fetch", "网页抓取", ("web_page",)
    enabled_by_default, need_proxy = True, False

    def search(self, q: ResourceQuery) -> ResourceEnvelope:
        url = q.text if q.text.startswith(("http://", "https://")) else ""
        if not url:
            return ResourceEnvelope()
        html = SearchSource._http_get(url, q.timeout)
        title, text = _extract_title_and_text(html)   # 简单正则/HTMLParser，够用
        return ResourceEnvelope(resources=[{
            "kind": "web_page", "title": title, "url": url, "source": self.id,
            "native_id": url, "summary": text[:8000], "content_hash": _hash_url(url),
        }])

class Ed2kResourceSource(ResourceSource):
    """ed2k 网络搜索：ed2k.py::search 返回 16B hash → ed2k:// 链接。"""
    id, name, kinds = "ed2k", "eD2K", ("ed2k",)
    enabled_by_default, need_proxy = True, False

    def search(self, q: ResourceQuery) -> ResourceEnvelope:
        from .. import ed2k
        rows = ed2k.search(q.text, timeout=q.timeout, max_results=q.limit)[:q.limit]
        return ResourceEnvelope(resources=[{
            "kind": "ed2k", "title": r["name"], "url": _ed2k_uri(r),
            "source": self.id, "native_id": r["hash"],
            "metadata": {"size": r["size"], "sources": r.get("sources", 0)},
        } for r in rows])
```

### 2.4 注册表与兼容调用路径

```python
# magent/sources/registry.py  (v3 新增)
UNIFIED: dict[str, ResourceSource] = {}
for _s in sources.SOURCES:                        # 老 16 个适配器
    UNIFIED[_s.id] = LegacyMagnetAdapter(_s)
for _s in (Ed2kResourceSource(), SubtitleResourceSource(), WebPageResourceSource()):
    UNIFIED[_s.id] = _s

def select_unified(cfg: dict, key: str, kinds: tuple[str, ...] = ()) -> list[ResourceSource]:
    if key == "all":
        proxy = cfg.get("proxy") or RUNTIME.get("auto_proxy", "")
        return [s for s in UNIFIED.values()
                if sources.is_enabled(_unwrap(s), cfg)
                and not (s.need_proxy and not proxy)
                and (not kinds or set(s.kinds) & set(kinds))]
    s = UNIFIED.get(key)
    return [s] if s else []
```

**迁移路径（分三步，风险递增）**：

1. **v3.0**：`ResourceSource` 与 `LegacyMagnetAdapter` 上线；UI 的 `_web_search()` 改成调用 `ResourceSource` 后**立即把 `ResourceDict` 转回老 `r` 字段**喂给现有 `_on_search_done`/`upsert_web`，界面零变化。
2. **v3.1**：新 kind（ed2k/字幕）通过统一注册表进入同一搜索框（UI 加一个“资源类型”下拉），结果按 kind 渲染不同列；老磁力路径仍然并行。
3. **v3.2+**：UI 全面改用 `Resource`；老 `SearchResult` 只作为兼容层存在（保留测试），不再新增字段。

---

## 3. 爬虫调度架构（轻量任务调度框架）

### 3.1 设计目标与取舍

- **不引入 Celery/Ray**：进程内 `ThreadPoolExecutor` + SQLite 任务表 + 稳定线程分工即可；个人单机工具，部署复杂度必须为零。
- **不用 asyncio**：延续 TECH_DESIGN.md 的实测结论（Windows Proactor + UDP 限速失效）；DHT spider 继续独占自己的阻塞 socket 线程。
- **DB 即队列**：任务持久化在 SQLite，进程崩溃/重启后未完成的任务恢复；和现有 `download_task`、`pending()`、`crawl_cursor` 范式一致。
- **并发模型**：固定小线程池（默认 4~6 worker，可配），DHT/MetadataWorker/DownloadWorker 保持独立长驻线程，不塞进通用池。

### 3.2 任务模型与队列表

```sql
CREATE TABLE IF NOT EXISTS crawl_task(
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL,           -- search|fetch|discover|dht_sample|metadata|subscribe|probe
    source_id   TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL DEFAULT '{}',  -- ResourceQuery 序列化 / url / infohash
    priority    INTEGER NOT NULL DEFAULT 5,   -- 0 最高，9 最低
    state       TEXT NOT NULL DEFAULT 'queued', -- queued|running|done|failed|dead
    attempts    INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    run_after   INTEGER NOT NULL,        -- 不早于该时间执行（退避/定时）
    created_at  INTEGER NOT NULL,
    started_at  INTEGER,
    finished_at INTEGER,
    last_error  TEXT NOT NULL DEFAULT '',
    result_count INTEGER NOT NULL DEFAULT 0,
    dedup_key   TEXT NOT NULL DEFAULT '' -- 相同 key 的 queued 任务只保留一条
);
CREATE INDEX IF NOT EXISTS idx_task_ready
    ON crawl_task(state, priority, run_after) WHERE state='queued';
CREATE UNIQUE INDEX IF NOT EXISTS idx_task_dedup
    ON crawl_task(dedup_key) WHERE state='queued' AND dedup_key <> '';
```

**任务类型**：

| kind | 说明 | 产生者 | 执行者 |
|---|---|---|---|
| `search` | 一次源搜索（文本查询） | UI 搜索框 / 订阅 | 通用 worker 池 |
| `fetch` | 抓某资源详情/正文 | 搜索结果 enrich | 通用 worker 池 |
| `discover` | 从站点种子页发现新链接 | 订阅/手动 | 通用 worker 池 |
| `dht_sample` | BEP-51 采样轮次 | 定时器 | Spider 线程（只发信号） |
| `metadata` | infohash → BEP-9 元数据 | 现有 `pending()` | MetadataWorker 线程 |
| `subscribe` | 周期性重跑的搜索/抓取 | 用户订阅 | 定时器 → 生成 search/fetch |
| `probe` | 源健康探测 | 启动/UI | 通用 worker 池 |

### 3.3 调度器骨架

```python
# magent/scheduler.py  (v3 新增)
from __future__ import annotations
import json, queue, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor, Future
from dataclasses import dataclass, asdict
from . import config
from .models import ResourceDict
from .sources.registry import UNIFIED, select_unified

@dataclass
class CrawlTask:
    kind: str
    source_id: str = ""
    payload: dict = None
    priority: int = 5
    run_after: float = 0.0
    attempts: int = 0
    max_attempts: int = 3
    dedup_key: str = ""

class Scheduler:
    """固定小线程池 + SQLite 持久化队列 + 每源令牌桶限速。"""
    def __init__(self, storage, cfg: dict, on_resources, on_progress=None):
        self.storage, self.cfg = storage, cfg
        self.on_resources = on_resources      # callback(list[ResourceDict])
        self.on_progress = on_progress or (lambda d: None)
        self.stop = threading.Event()
        self.pool = ThreadPoolExecutor(
            max_workers=int(cfg.get("crawl_workers", 4)), thread_name_prefix="crawl")
        self._inflight: dict[Future, int] = {}
        self._rate = _TokenBucket(rate=float(cfg.get("req_per_sec", 2.0)), capacity=5.0)
        self._source_rate: dict[str, _TokenBucket] = {}   # 每源独立限速
        self._futures_lock = threading.Lock()
        self._dispatch_thread = threading.Thread(target=self._dispatch_loop, name="sched-dispatch", daemon=True)
        self._retry_thread = threading.Thread(target=self._retry_loop, name="sched-retry", daemon=True)

    def start(self):
        self._recover()                       # 把上次 running 的任务复位为 queued
        self._dispatch_thread.start(); self._retry_thread.start()

    def stop_and_join(self, timeout=8.0):
        self.stop.set(); self.pool.shutdown(wait=False, cancel_futures=True)
        for t in (self._dispatch_thread, self._retry_thread):
            t.join(timeout)

    # ---------- 入队 ----------
    def enqueue(self, task: CrawlTask) -> int:
        key = task.dedup_key or _dedup_key(task)
        now = int(time.time())
        c = self.storage.conn()
        cur = c.execute(
            "INSERT OR IGNORE INTO crawl_task(kind, source_id, payload_json, priority,"
            " state, max_attempts, run_after, created_at, dedup_key)"
            " VALUES(?,?,?,?,'queued',?,?,?,?)",
            (task.kind, task.source_id, json.dumps(task.payload or {}, ensure_ascii=False),
             task.priority, task.max_attempts, now + int(task.run_after), now, key))
        c.commit()
        return cur.lastrowid

    def enqueue_search(self, sources, query, priority=5):
        for s in sources:
            self.enqueue(CrawlTask("search", s.id, asdict(query), priority,
                                   dedup_key=f"search|{s.id}|{query.text}|{query.cursor}"))

    # ---------- 调度 ----------
    def _dispatch_loop(self):
        while not self.stop.is_set():
            slots = int(self.cfg.get("crawl_workers", 4)) - len(self._inflight)
            if slots <= 0:
                time.sleep(0.1); continue
            rows = self.storage.conn().execute(
                "SELECT * FROM crawl_task WHERE state='queued' AND run_after<=?"
                " ORDER BY priority ASC, created_at ASC LIMIT ?",
                (int(time.time()), slots)).fetchall()
            for row in rows:
                self._claim(row)             # UPDATE ... WHERE state='queued'（原子认领）
                fut = self.pool.submit(self._run_one, dict(row))
                with self._futures_lock:
                    self._inflight[fut] = row["id"]
                fut.add_done_callback(self._on_done)
            time.sleep(0.05 if rows else 0.2)

    def _claim(self, row):
        c = self.storage.conn()
        c.execute("UPDATE crawl_task SET state='running', started_at=?, attempts=attempts+1"
                  " WHERE id=? AND state='queued'", (int(time.time()), row["id"]))
        c.commit()

    def _run_one(self, row: dict) -> list[ResourceDict]:
        src = UNIFIED.get(row["source_id"])
        if src is None:
            return []
        bucket = self._source_rate.setdefault(src.id, _TokenBucket(
            rate=float(getattr(src, "rate_limit", self.cfg.get("req_per_sec", 2.0))), capacity=3.0))
        bucket.acquire(timeout=row["payload"].get("timeout", 12.0))  # 限速阻塞有上限
        if row["kind"] == "search":
            env = src.search(ResourceQuery(**row["payload"]))
        elif row["kind"] == "fetch" and hasattr(src, "fetch"):
            env = src.fetch(row["payload"]["resource"])
        else:
            return []
        return env.resources

    def _on_done(self, fut: Future):
        with self._futures_lock:
            tid = self._inflight.pop(fut, None)
        if tid is None:
            return
        try:
            resources = fut.result()
            self.on_resources(resources)     # 主线程回调由 UI 层保证（Qt signal）
            self._finish(tid, "done", len(resources), "")
        except Exception as e:
            self._fail(tid, str(e))

    def _fail(self, tid, err):
        c = self.storage.conn()
        row = c.execute("SELECT attempts, max_attempts FROM crawl_task WHERE id=?", (tid,)).fetchone()
        if row and row["attempts"] < row["max_attempts"]:
            backoff = min(300, 2 ** row["attempts"])   # 指数退避 2/4/8… ≤300s
            c.execute("UPDATE crawl_task SET state='queued', run_after=?, last_error=?"
                      " WHERE id=?", (int(time.time()) + backoff, err[:500], tid))
        else:
            c.execute("UPDATE crawl_task SET state='dead', last_error=?, finished_at=?"
                      " WHERE id=?", (err[:500], int(time.time()), tid))
        c.commit()

    def _retry_loop(self):
        """兜底：把卡在 running 超过 10 分钟的任务（进程崩溃遗留）复位。"""
        while not self.stop.is_set():
            c = self.storage.conn()
            c.execute("UPDATE crawl_task SET state='queued', run_after=? "
                      "WHERE state='running' AND started_at < ?",
                      (int(time.time()) + 2, int(time.time()) - 600))
            c.commit()
            time.sleep(30)

    def _recover(self):
        c = self.storage.conn()
        c.execute("UPDATE crawl_task SET state='queued', run_after=? WHERE state='running'",
                  (int(time.time()),))
        c.commit()

class _TokenBucket:
    """最小令牌桶：rate 个/秒，容量 capacity；acquire 阻塞但不超过 timeout。"""
    def __init__(self, rate: float, capacity: float):
        self.rate, self.capacity = max(0.01, rate), capacity
        self.tokens, self.last, self.lock = capacity, time.monotonic(), threading.Lock()

    def acquire(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        with self.lock:
            while self.tokens < 1:
                now = time.monotonic()
                self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.rate)
                self.last = now
                if self.tokens >= 1:
                    break
                if now >= deadline:
                    return False
                time.sleep(min(0.05, deadline - now))
            self.tokens -= 1
            return True
```

### 3.4 五个设计要点逐条说明

1. **任务队列与优先级**：`crawl_task` 表持久化；`priority` 0（用户点击的即时搜索）→ 9（后台订阅/低价值探测）；`ORDER BY priority, created_at` 保证“用户操作永远抢在后台任务前面”。同一 `dedup_key` 的 queued 任务唯一（部分唯一索引），避免重复点击堆任务。
2. **限速**：两层令牌桶——全局 `crawl_workers` 控制并发，源级 `_TokenBucket` 控制 QPS（默认每源 2 req/s，站点可在 `rate_limit` 属性覆盖）。DHT 的 `out_pps` 限速继续由 Spider 自己的墙时钟节拍负责，不进通用池。
3. **失败重试**：指数退避（2/4/8…≤300s）+ `max_attempts=3`；`partial=True` 的搜索结果**算成功**（保留部分结果），只有真正异常/硬超时才重试；`dead` 任务保留最后一条错误供 UI 诊断；`run_after` 也用于定时订阅。
4. **持久化**：任务表 + `crawl_cursor` 订阅位点；进程重启 `_recover()` 复位 running；`_retry_loop` 每 30s 兜底清理超 10 分钟的僵尸 running。DHT 路由表继续用现有 `routing_table.json` 快照，不迁到 SQLite（格式已稳定、负载低）。
5. **与现有三线程的关系**：Spider/MetadataWorker/DownloadWorker 仍是长驻线程，其“任务”分别由 `sink: Queue`、`pending()`、`download_task` 驱动；调度器只管 HTTP 类采集（search/fetch/discover/probe/subscribe）。这样改动面最小、行为可预测。

### 3.5 订阅（定时挖掘）

```python
# 订阅配置存 crawl_cursor，示例行：
# name='sub:javdb:番号', scope='javdb-search', cursor='{"query":"ABP"}',
# next_run=..., enabled=1
def _subscription_loop(self):     # 可并入 _retry_thread
    for row in self.storage.conn().execute(
            "SELECT * FROM crawl_cursor WHERE enabled=1 AND next_run<=?", (int(time.time()),)):
        p = json.loads(row["cursor"] or "{}")
        self.enqueue_search(select_unified(self.cfg, row["scope"]), ResourceQuery(**p), priority=8)
        # 成功后由 _on_done 更新 next_run=now+interval；失败沿用 crawl_task 退避
```

---

## 4. 关联图谱 / 多维度挖掘（SQLite 边表，不用 Neo4j）

### 4.1 关系模型

边表 `resource_edge(src_id, dst_id, relation, weight, evidence, created_at, updated_at)` 已在 1.3 给出。关系类型（开放集合）：

| relation | 语义 | 示例 |
|---|---|---|
| `contains` | A 包含 B（源站/种子→文件/字幕） | 种子 → 文件、文章 → 图片 |
| `found_on` | 资源在站点/网页上被发现 | 磁力 → JavDB 详情页 |
| `same_as` | 同一实体的不同来源表示 | apibay 磁力 ↔ DHT 磁力 |
| `subtitle_of` | 字幕对应某视频/磁力 | SubHD 字幕 → 磁力 |
| `seen_via` | DHT 节点观察到 infohash | DHT 节点 → infohash（双向记录，反向查“该 hash 见于哪些节点”） |
| `derived_from` | 由某资源派生 | 搜索结果 → 原始网页 |
| `mentions` | 文章提到某资源 | 文章 → 磁力/站点 |
| `downloads` | 下载任务指向资源 | download_task → resource |
| `member_of` | 站点的子版块/集合 | 站点 → 栏目 |

**边的写入时机**：

- `upsert_web()` 双写资源时，写入 `found_on(magnet→site)`（若 `source` 对应一个 `site` 资源）。
- `javdb.detail()` 解析出 magnets 后，写 `found_on(magnet→web_page)` + `mentions(web_page→magnet)`；详情里的预览图/评论作为 `web_page` 资源的 `metadata` 或子资源。
- `subs.search_all()` 结果按标题/番号匹配本地磁力时，写 `subtitle_of(subtitle→magnet)`（匹配用简单归一化标题 + infohash 前缀，宁缺勿滥）。
- Spider `_harvest()` 时：把发送 `get_peers/announce_peer` 的 `(ip, port, node_id)` 作为一个 `dht_node` 资源写入/更新，并写 `seen_via(node→magnet)`；这是 DHT 节点首次进入 DB 的入口（现在只在内存路由表里）。
- 下载任务创建时写 `downloads(task→resource)`（任务 id 与 resource id 不同域，可在 `download_task.resource_id` 列上直接查，边表可选）。

### 4.2 查询示例

**Q1：找出某网站（站点资源）关联的所有资源和最近活动**

```sql
WITH site AS (
    SELECT id FROM resource WHERE kind='site' AND url LIKE '%javdb.com%'
)
SELECT r.id, r.kind, r.title, r.url, r.source,
       r.updated_at, r.last_seen_at, e.relation,
       CASE WHEN e.src_id = s.id THEN 'out' ELSE 'in' END AS direction
FROM site s
JOIN resource_edge e ON e.src_id = s.id OR e.dst_id = s.id
JOIN resource r ON r.id = CASE WHEN e.src_id = s.id THEN e.dst_id ELSE e.src_id END
ORDER BY COALESCE(r.last_seen_at, r.updated_at) DESC
LIMIT 100;
```

**Q2：一个磁力链接的完整画像（它出现在哪些网站、有哪些字幕、被哪些 DHT 节点见过）**

```sql
WITH m AS (SELECT id FROM resource WHERE kind='magnet' AND native_id = ?)
SELECT r.kind, r.title, r.url, r.source, e.relation,
       CASE WHEN e.src_id = m.id THEN 'out' ELSE 'in' END AS dir
FROM m JOIN resource_edge e ON e.src_id = m.id OR e.dst_id = m.id
JOIN resource r ON r.id = CASE WHEN e.src_id = m.id THEN e.dst_id ELSE e.src_id END
ORDER BY e.relation, r.updated_at DESC;
```

**Q3：多跳挖掘——“从这个网站找到的磁力，还能追到哪些字幕”**

```sql
WITH RECURSIVE hop(src, dst, depth, path) AS (
    SELECT src_id, dst_id, 1, src_id || ',' || dst_id
    FROM resource_edge WHERE src_id = :site_id
    UNION ALL
    SELECT h.src, e.dst_id, h.depth + 1, h.path || ',' || e.dst_id
    FROM hop h JOIN resource_edge e ON e.src_id = h.dst
    WHERE h.depth < 3 AND instr(h.path, ',' || e.dst_id || ',') = 0
)
SELECT DISTINCT r.id, r.kind, r.title, r.url, MIN(h.depth) AS depth
FROM hop h JOIN resource r ON r.id = h.dst
WHERE r.kind IN ('subtitle', 'magnet', 'web_page')
GROUP BY r.id ORDER BY depth, r.updated_at DESC LIMIT 100;
-- 深度限制 3 是硬约束：SQLite 递归 CTE 在出度高的图上很容易爆炸，
-- 单机工具必须限定跳数 + LIMIT；不做全图遍历。
```

**Q4：跨源同一实体折叠展示**

```sql
SELECT content_hash, COUNT(*) AS sources,
       GROUP_CONCAT(DISTINCT source) AS source_list,
       MAX(quality) AS best_quality
FROM resource WHERE content_hash <> ''
GROUP BY content_hash HAVING sources > 1 ORDER BY sources DESC LIMIT 50;
```

### 4.3 图谱维护与性能护栏

- `ref_count` 在写边时 `+1`、删边时 `-1`；用于优先展示“被多方引用”的资源，也可作为 GC 阈值（v3.2+ 才考虑清理）。
- 边表用 `(src_id, dst_id, relation) UNIQUE` 幂等 upsert；`evidence` 存规则名/片段，便于回溯“这条边凭什么存在”。
- 查询永远带 `LIMIT` + 深度上限；禁止 `SELECT * FROM resource_edge` 拉全表到 Python。
- `PRAGMA foreign_keys=ON` 已在现有连接里开启，级联删除保证资源删除不留孤儿边。
- 不做图算法库/networkx；“中心度/最近活动”用 `ref_count` + `updated_at` 排序近似即可。

---

## 5. 分阶段演进路线（v3.0 → v3.x）

> 总原则：**个人开发者维护的单机工具，不做分布式、不做微服务、不做 ORM、不引入新运行时**。每个阶段必须可独立发布、可回滚；后一阶段以前一阶段稳定为前提。

### 阶段总览

| 阶段 | 目标 | 改动范围 | 复杂度 | 主要风险 | 顺序理由 |
|---|---|---|---|---|---|
| **v3.0 地基与兼容** | 统一资源模型 + 统一接口 + 双写迁移；对外行为零变化 | `models.py`（新）、`storage.py`（ additive schema + 双写 + 回填）、`sources/resource_source.py` + `registry.py`（新）、`tests/test_storage.py` 扩展 | 中 | 迁移事故（老库启动失败/数据丢失）；FTS 探测差异 | **必须最先做**：后面所有能力都依赖这张表，且这是唯一“改错会丢用户数据”的阶段 |
| **v3.1 统一采集调度** | 搜索编排从 UI 下沉到 `Scheduler`；ed2k/字幕以新 kind 进入统一结果 | `scheduler.py`（新）、`main_window.py` 的 `_web_search/_on_search_done` 改造、`sources/ed2k_resource.py` + `subtitle_resource.py`（新）、`crawl_task` 表 | 中高 | UI 线程/信号回调竞态；调度器把现有源搜索拖慢 | 模型稳定后再动编排；保留老路径开关，灰度切换 |
| **v3.2 图谱与 DHT 节点入库** | 边表落地；DHT 节点首次持久化；JavDB/字幕关联边；关系查询面板 | `storage.py`（边写入 API）、`dht/spider.py`（写 node 资源 + seen_via）、`javdb.py`/`subs.py`（写边）、UI 新增“关联资源”面板 | 中 | DHT 高频节点写入放大 DB；边误关联污染展示 | 关联需要“有东西可关联”，必须等 v3.0/v3.1 数据进来后做 |
| **v3.3 订阅与深度挖掘** | 定时订阅、游标续爬、网页正文抓取、多跳查询入口 | `crawl_cursor` 激活、`Scheduler` 订阅循环、`WebPageResourceSource` 增强、UI 订阅管理 | 中 | 目标站点反爬/封 IP；无限爬取占资源 | 依赖调度器与图谱都稳定；属于“锦上添花”的深挖能力 |
| **v3.4 的产品化收尾** | 品牌切换（蛛丝马迹/Traceweave）、规则包 JSON、DB 真相源切换评估、打包与迁移脚本 | UI 文案/图标/打包 spec、规则包加载器、可选 `resource` 只读→主用切换 | 低~中 | 改名导致配置/数据目录断层；规则包安全（只加载公开配置，不执行代码） | 技术底座完成后再做品牌与体验收尾，避免边改架构边改名字 |

### v3.0 详细实施清单（最先做的那一批）

1. `magent/models.py`：`Resource` dataclass、`ResourceDict` TypedDict、`resource_from_legacy()`。
2. `magent/storage.py`：`_init_schema()` 内依次执行——①建新表（含 FTS 探测）②回填（带 `schema_meta` 幂等标记、显式 `resource.id=torrent.id`）③老表补列④建索引（**顺序不可颠倒**）；`upsert_*` 改双写事务；新增 `upsert_resource()/search_resources()`。
3. `magent/sources/resource_source.py` + `registry.py`：接口 + 老适配器包装，16 个源零改动。
4. `tests/test_storage.py` 增补：老库迁移、双写一致、FTS 降级、幂等回填、大库耗时。
5. **不改 UI**：`_web_search` 仍走老路径；v3.0 发布后观察一个版本周期确认无数据问题。

### 明确“不做”的清单（避免过度工程化）

- 不引入 Neo4j / networkx / Celery / Ray / Redis / SQLAlchemy / asyncio / alembic。
- 不在 v3.0~v3.3 迁移物理 DB 文件与配置目录（`magnet.db` → `traceweave.db` 的改名收益远小于风险）。
- 不把 16 个适配器重写成新接口（包装器足够；老代码经过大量真实站点验证，重写是纯风险）。
- 不做全图遍历/PageRank；递归查询硬限 3 跳。
- 不把 DHT socket 塞进通用线程池；不把 metadata 抓取与下载器合并 session（v2 已有明确结论：停止爬虫不应中断下载）。
- 不在没有用户反馈的情况下做“云同步/多端”；定位始终是本地单机工具。

### 各阶段验收标准（可落地的 Definition of Done）

- **v3.0**：`pytest tests/test_storage.py` 全绿；用仓库里的老库样例启动不报错、老数据可搜；`resource` 行数 == `torrent` 行数（存量）；UI 搜索/收藏/下载行为与 v2 完全一致。
- **v3.1**：搜索框可选 kind；ed2k/字幕结果能入库并在本地检索到；用户点击的搜索 P0 任务不被后台订阅饿死；单源失败不影响其它源（沿用现有行为）。
- **v3.2**：DHT 节点出现在 `resource` 表；Q1/Q2 查询在演示库上有结果；边写入幂等（重复搜索不产生重复边）。
- **v3.3**：订阅重启后从 `crawl_cursor` 续跑；抓取限速可被配置验证；连续 24h 运行无任务表无限膨胀。
- **v3.4**：品牌切换不丢配置/收藏/历史；规则包为纯 JSON 且解析失败自动回退内置列表。

---

## 6. 结论

v3 的本质不是“再写一套系统”，而是**在现有稳定骨架上加一层统一语言**：

1. 用 `resource` 表 + `metadata_json` + FTS5 给所有信息形态一个共同底座，老 `torrent` 表以 1:1 影子行方式零丢失接入；
2. 用 `ResourceSource` + `LegacyMagnetAdapter` 让 16 个已验证的磁力源零改动继续工作，同时让 ed2k/字幕/网页抓取说同一种语言；
3. 用 SQLite `crawl_task` + 小线程池 + 令牌桶 + 指数退避做“够用”的持久调度，坚决不引入重量级框架；
4. 用 `resource_edge` 边表把“蜘蛛网”的关联显式化，查询限定跳数与 LIMIT，保持单机可预测性；
5. 按 v3.0（地基）→ v3.1（调度）→ v3.2（图谱）→ v3.3（订阅）→ v3.4（产品化）推进，每一步都能独立发布和回滚。

最先做的是 v3.0 的“双写 + 回填 + 幂等迁移测试”——它既是所有后续能力的地基，也是唯一一个出错会伤到用户既有数据的阶段。
