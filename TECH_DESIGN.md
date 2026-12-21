# MagnetSearch 技术方案 v1.0

> 磁力链接搜索桌面软件 · 只索引元数据，不下载任何内容文件

## 1. 已确认决策

| 决策点 | 选型 |
|---|---|
| 技术栈 | Python 3.12 + libtorrent 2.x + PySide6 + SQLite/FTS5 |
| 爬取策略 | 混合模式：被动嗅探（announce_peer / get_peers 查询）+ 主动路由表广度爬取 |
| 元数据 | 自动连接 peer，经 BEP-9 ut_metadata 拉取真实文件名/大小（仅元数据块） |
| 平台 | Windows 优先，架构保持跨平台隔离 |

## 2. 系统架构

```
┌─────────────────────────────────────────────────────┐
│ 展示层  PySide6 主窗口（独立进程）                    │
│   搜索框/过滤 │ 结果表 │ 收藏/历史 │ 统计状态栏       │
│   通过 QProcess 管理 crawl 子进程，轮询 stats.json    │
└──────────────────────┬──────────────────────────────┘
                       │ SQLite（共享库）+ stats.json
┌──────────────────────┴──────────────────────────────┐
│ 核心服务  Pipeline（单进程三线程，M3 升级为多进程）    │
│                                                     │
│  T1 Spider线程      T2 MetadataWorker线程            │
│  ├ 阻塞socket+select ├ libtorrent session            │
│  ├ KRPC 编解码      ├ magnet→add_torrent(upload_mode)│
│  ├ 路由表(LRU 4096) ├ pop_alerts→metadata_received   │
│  ├ 被动嗅探+主动爬取 └ 超时/重试管理                  │
│  ├ node ID 定期轮换(240s)采样键空间                  │
│  └ infohash → sink:Queue                            │
│            │                                        │
│  T3 DbWriter线程：批量 executemany 入库（削峰去重）   │
└─────────────────────────────────────────────────────┘
```

设计要点：

1. **DB 即队列**：爬虫发现 infohash 直接落库（`metadata_at IS NULL` 即待抓取），元数据线程轮询取活。进程崩溃不丢数据，无需额外消息中间件。
2. **UI 与爬虫线程模型（2026-12 修正）**：实际代码中 `Pipeline` 是在 UI 进程内直接以三线程方式启停（`main_window.toggle_crawler()` 直接 new 一个 `Pipeline` 实例并 `start()`），**并非独立子进程**——这意味着 libtorrent 原生扩展一旦崩溃会连带拖垮 UI；界面轮询 `data/stats.json`（2s）与 SQLite 获取实时状态这部分属实。真正的子进程隔离（收窄为仅 `MetadataWorker` 一个组件 + supervisor 重启监督）评估后本轮 v2.0 暂不实施，留作 M3 按触发条件（如实测遇到崩溃问题）再做，详见 `RESEARCH_v2_pipeline.md`/`PROPOSAL_v2.md`。
3. **线程内连接**：SQLite 每线程独立连接（WAL 模式 + busy_timeout），读写互不阻塞。
4. **刻意不用 asyncio**：Windows Proactor 事件循环在 UDP 高收发负载下 timer 会被 I/O 完成事件提前唤醒（实测 `asyncio.sleep(6.7ms)` 平均 0.009ms 即返回，限速失效 47000 包/秒）。改用阻塞 socket + `select` 超时门控 + 墙时钟节拍，行为可预测。

## 3. 协议实现要点

### 3.1 DHT（BEP-5）— `dht/krpc.py` + `dht/spider.py`
- Bootstrap：router.bittorrent.com / dht.transmissionbt.com / router.utorrent.com / router.bitcomet.com / dht.libtorrent.org
- 对外正常应答 ping/find_node/get_peers（含 token 与最近 8 节点），做"好公民"换取持续查询流入
- 被动采集：他人查询中 `a.info_hash`（get_peers/announce_peer）→ infohash
- 主动采集：按 `out_pps` 限速向路由表节点发 find_node（随机 target），扩大路由表→放大被动流入
- compact node 编解码仅 IPv4（26 字节/节点），IPv6 列入 M3

### 3.2 元数据抓取（BEP-9/10）— `metadata.py`
- `lt.parse_magnet_uri` → `save_path=data/meta_tmp` → **`torrent_flags.upload_mode`**（不下载 payload）
- 监听 `metadata_received_alert` → `torrent_file()` 提取 name/total_size/文件清单（上限 1000 行）→ 入库 → `remove_torrent(delete_files)`
- 超时（默认 90s）与重试（默认 2 次）后放弃，避免僵尸队列

### 3.3 Magnet URI — `magnet.py`
- 支持 `urn:btih:` 40 位 hex 与 32 位 Base32；`urn:btmh:`（v2 multihash）保留原值
- 提取 `dn`（显示名兜底）/ `xl` / `tr`

### 3.4 Bencode — `bencode.py`（自研，零依赖）
- 严格校验：负长度、前导零、越界、深层递归均抛 `ValueError`，对外部网络数据安全

## 4. 数据模型（SQLite）

```sql
torrent(id, infohash UNIQUE, name, total_size, file_count, ext,
        source, attempts, discovered_at, metadata_at)
file(id, torrent_id→CASCADE, path, size)          -- 元数据文件清单
torrent_fts  -- FTS5 外部内容表(content='torrent')，trigram 分词
             -- 中文/子串搜索可用；不可用时自动降级 unicode61 → LIKE
search_history(query PK, ts) / favorite(torrent_id PK, ts)
```

- 部分索引 `idx_torrent_pending ON torrent(metadata_at) WHERE metadata_at IS NULL` 加速取活
- 搜索策略：长度≥3 且 FTS 可用 → MATCH（带前缀通配）→ 0 命中或短查询 → LIKE 兜底

## 5. 资源与合规控制

| 项 | 措施 |
|---|---|
| 带宽 | `out_pps` 默认 150 包/秒（0–2000 可配），令牌间隔发包 |
| 内存 | 路由表 4096 上限、seen 去重集 20 万裁剪、结果查询默认 LIMIT 200 |
| 隐私 | 全部数据本地存储；无遥测；禁用 UPnP/NAT-PMP/LSD；upload_mode 不回传数据 |
| 合规 | 不含任何下载/做种功能；README 附合规声明 |
| 安全 | SQL 全参数化；UI 富文本转义；bencode 解码防畸形包 |

## 6. 里程碑

- **M1（本交付）**：核心模块 + CLI + 最小 UI + 单元测试 + 真实网络冒烟
- **M2**：完整 UI（分页/标签/历史面板/设置对话框增强）、导入导出增强、垃圾资源启发式过滤
- **M3**：爬虫拆独立进程、IPv6、打包（PyInstaller + Inno Setup）、安装包与文档定稿
