# BTSOU 类软件如何实现：公开资料核查、架构判断与 MagnetSearch 借鉴方案

> 调研日期：2026-12-21
> 调研对象：用户所说的“BTSOU / BT搜 / BTSOW / 磁力猫类软件”，以及它们与 MagnetSearch 现有 DHT 爬虫、站点聚合能力的关系。
> 方法：联网核查公开网页、开源仓库、协议标准，并与本仓库代码和 `HANDOFF.md` 逐项交叉核对。
> 证据分级：
>
> - **【公开事实】**：公开页面/源码/协议文档明确写出的内容（不代表这些内容一定真实可靠，尤其是下载站与 SEO 页面）。
> - **【合理推测】**：基于公开事实与同类系统架构作出的推断，不能当作 BTSOU 内部实现定论。
> - **【本项目事实】**：直接来自本仓库代码或本仓库实测记录。
>
> 关键限制：**没有找到 BTSOU 官方技术白皮书、公开源码或官方 API 文档**。因此不能把“某下载站的宣传语”或“另一个同名网站的自述”当成 BTSOU 的内部实现。本报告明确区分“BTSOU 客户端本身”和“它查询的后端/资源库”。

---

## 1. 先澄清：BTSOU、BTSOW、BT Soul 不是同一个东西

| 名称 | 公开资料中呈现的形态 | 对“数据来源”问题的意义 |
|---|---|---|
| **BTSOU（Windows 桌面软件）** | 【公开事实】下载站描述为 Windows 绿色软件、约 17–18 MB、依赖 .NET Framework 4.5.2；支持 BT 磁力链、ED2K、网址三类搜索；可修改 `ResourceLibrary.ryx` 搜索规则、点击“更新资源库”、切换搜索线路；结果可复制磁力、导入迅雷/qBittorrent，部分版本宣传“在线云播/高速下载”。游侠页面还明确提到“无法连接服务器”“软件长时间无法加载完成”“资源库被河蟹需要联系作者更新”等故障场景。 | 它**首先是一个多资源库/多线路聚合客户端**。公开资料没有证明它在本机跑 DHT 爬虫。它“不需要种子就能搜到全网”的用户体验，可以由后端资源库/线路提供，并非一定来自本地 DHT 嗅探。 |
| **BTSOW（带 W，常指网站/站点爬虫）** | 【公开事实】GitHub 上的 `Robinsir/BTSOW` 是 Electron + Vue + Element + Node.js 项目，README 写明“BTSOW 搜索功能（爬虫）”“爬取电影榜单”“复制磁链”“可修改爬虫地址”“可设置代理”。另有 `Llfeng18/Magnet_Searcher` 等 Python 项目直接爬取 BTSOW 搜索页。 | 这是**抓某个站点页面**的路线，不是自建 DHT 索引。BTSOW 网站本身是否用 DHT，公开资料只能泛泛声称“DHT 索引”，没有架构证据。 |
| **BT Soul（安卓端名称相近）** | 【公开事实】下载站页面称其为“DHT 磁力索引版”，描述“接入 DHT 网络后自动与全球公开节点建立连接，持续抓取资源哈希与元数据”“多源结果聚合”“首次启动需等待节点预热 1–2 分钟”“不能离线使用”“不内置下载器”。 | 这类页面没有源码/白皮书支撑，且下载站文案有营销成分，只能作为**产品宣传层面的线索**，不能当作实现定论。它至少说明“本地 DHT + 后端索引”是这类产品对外的常见叙事。 |
| **BTSU（开源参考实现）** | 【公开事实】GitHub `peitaosu/BTSU`（已归档）README 写明用 `p2pspider` 从 DHT 网络抓种子文件，用 `transmission` 解析入库，用 Django 提供网站，另有 `fs_watchdog.py` 持续更新数据库，并可对接 Transmission Web 下载。 | 它是“**DHT 爬虫 + 中心索引数据库 + Web 服务**”这类架构的公开样板，可作为工程参考；但它不是 BTSOU 源码。 |

**结论先行**：公开资料不支持“BTSOU 是一款纯本地 DHT 嗅探、完全不需要任何服务器的软件”这一说法。更稳妥的判断是：Windows 版 BTSOU 主要是**资源库/线路聚合客户端**；它搜索能力强，主要来自作者维护的多个外部索引源与规则更新，而不是公开证据能证实的本地 DHT 爬虫。与此同时，“DHT 爬虫 + 中心索引 + 关键词检索”确实是 BT 搜索类产品的通用底座，BTSOU 的后端资源库是否自建 DHT、是否调用私有 API，公开资料无法确证。

---

## 2. 查证到的公开事实

### 2.1 Windows 版 BTSOU：多资源库聚合，而非已证实的本地 DHT 软件

来源：脚本之家、游侠网、数码之家 2023 年帖子（见第 8 节链接）。

- 【公开事实】脚本之家页面：“结合多个资源库给予稳定的高品质磁力链搜索”“高手可以自行修改 `ResourceLibrary.ryx` 文件，编写属于自己的搜索规则”“小白还可以直接点击‘更新资源库’使用作者编写的资源库”。
- 【公开事实】同页 FAQ：“提示‘无法连接服务器……’请使用正常网络”“软件长时间（超过 1 分钟）无法加载完成”“资源库被河蟹需要联系作者更新”。
- 【公开事实】游侠页面：“内置了多条搜索线路，不同线路覆盖的资源库范围有所差异”“切换搜索源/线路”“资源库暂未收录，建议尝试更换关键词或切换搜索源线路”。
- 【公开事实】数码之家 2023 年帖子：“BTSOU 是一款本地 BT 搜索软件，自身不自带任何 BT 资源，但是集合了多家 BT 搜索资源库，能够一次性搜索多种 BT 资源库”“支持精准匹配”“右键导入迅雷快速下载，也支持复制磁力或者转换成种子文件”。
- 【公开事实】多个下载站版本描述不一致（v22.11.10、v25.x、v26.x），且页面含大量推广/AI 生成内容，可信度有限。

**从这些事实能推出的边界**：

1. 它至少有一个**外部资源库发现/更新机制**（`ResourceLibrary.ryx` + “更新资源库” + 服务器提示）。
2. 它把一次查询分发到多个线路/资源库，再聚合展示——这与本项目的 `magent/sources/` 插件架构同类。
3. 它不托管种子文件；结果给的是磁力/ED2K/网址链接；下载交给第三方客户端，或走页面宣传的“云播/高速下载”链路。
4. **公开资料没有给出本地 DHT 节点数、爬虫日志、KRPC/GUI 文档，也没有展示 `sample_infohashes` 或 ut_metadata 相关实现**，因此不能据此断言它本机跑 DHT。

### 2.2 “BT 搜索引擎”类网站：中心化索引服务，底层数据来自 DHT

来源：`btsousuoyinqing.cn/about/`（页面自称“bt搜索引擎”，更新于 2026-06-20）。这不是 BTSOU 客户端的官网，但能代表同类中文 BT 搜索引擎公开宣称的架构。

- 【公开事实】页面自述：“底层是一套持续运行的 DHT 网络爬虫，它从公开的分布式哈希表节点中抓取磁力链接的元数据——包括文件名、文件大小、Info Hash、做种数量、下载热度等——并建立结构化索引。”
- 【公开事实】“DHT 网络是去中心化的 P2P 协议网络……爬虫节点接入这张网络，持续监听并收集新出现的 Info Hash 及其对应的元数据，然后在自己的数据库里建立可检索的索引。”
- 【公开事实】“任何人都可以向 DHT 网络发布磁力链接，平台无法在数据入库前对每一条内容做人工审核。”
- 【公开事实】自述规模与频率：索引 5000 万+、月活 120 万+、24h 数据全量同步、热门资源元数据每 6 小时刷新；发展历程称 2021 年不足 50 万、2022 年破 1000 万、2024 年破 3000 万、2026 年破 5000 万；搜索响应 300ms 内。
- 【公开事实】自述只索引元数据、不托管文件、不提供下载服务；用户复制磁力导入 qBittorrent/Transmission 等客户端。
- 【注意】这些数字是**网站自宣称**，没有第三方审计；页面还出现“+86-400-000-0000”这类占位联系方式，应降低对运营细节的信任，但不影响其说明的典型架构。

### 2.3 协议层事实：为什么 DHT 爬虫能“无需种子”发现资源

来源：BEP-5、BEP-9、BEP-51、libtorrent 官方文档。

- 【公开事实】BEP-5：BitTorrent DHT 基于 Kademlia、跑在 UDP 上；DHT **本身存的是 peer 联系信息**，不是文件名全集。四种查询：`ping`、`find_node`、`get_peers`、`announce_peer`。
- 【公开事实】BEP-5：`get_peers` 查询携带 20 字节 `info_hash`；若被查询节点有 peers，返回 `values`；否则返回离该 infohash 最近的 K 个节点和 `token`。`announce_peer` 携带同一个 infohash 并需要 token。
- 【公开事实】BEP-51（Draft）明确写道：DHT 索引“already is possible and done in practice by **passively observing get_peers queries**”，但该方法低效、偏向拥有大量独立 IP 的索引者，还会诱发伪造 node ID、污染路由表等不良行为；`sample_infohashes` RPC 让单个节点“should be able to survey the entire DHT within a few hours”，且**典型用途是少数专门索引者建库，再通过 Web 服务或 feed 提供给终端用户**。
- 【公开事实】BEP-9：ut_metadata 扩展只传 `.torrent` 的 info 字典，分 16KiB 块，可用 infohash 校验；这正是“从 infohash 反查文件名/大小/文件列表”的标准路径。
- 【公开事实】libtorrent 官方 `add_torrent` 文档：设置 `torrent_flags::upload_mode` 可以让 magnet **只下载 metadata、不下载 payload**；本项目的 `MetadataWorker` 正是用这个机制。
- 【公开事实】libtorrent 2.1 Python API 文档提供 `session.dht_sample_infohashes(endpoint, target)`，说明 BEP-51 在 libtorrent 中有可用接口。
- 【关键含义】“无需种子、直接搜全网”的技术基础不是魔法：**DHT 网络上流动的是 infohash；搜索引擎把这些 hash 收集到自己的中心数据库；再用 BEP-9 补元数据；最后用倒排索引/FTS 提供关键词查询。**“去中心化”指的是 BT **下载寻址**不依赖单一中心服务器；“搜索体验”通常依赖一个或多个**中心化索引数据库**。

### 2.4 开源样板 BTSU：DHT 采集 + 中心数据库 + Web 服务

来源：GitHub `peitaosu/BTSU` README。

- 【公开事实】Step 1：在服务器用 pm2 cluster 运行 `p2pspider/index.js` 从 DHT 网络抓取 torrent 文件。
- 【公开事实】Step 2：用 `transmission-cli` 解析 `p2pspider/torrents` 下的 torrent，把 hash、name、magnet、info 写入 SQLite。
- 【公开事实】Step 3/4/5：Django runserver 提供网站；`keep_running.sh` 保活；`fs_watchdog.py` 监听新 torrent 并更新数据库。
- 【公开事实】Step 6：可配置 Transmission Web 下载 magnet。

这段公开实现把“客户端-服务端分工”展示得很清楚：**爬虫进程和存储/检索服务可以同机，也可以分离；终端用户访问的是检索服务，不是直接访问 DHT。**

---

## 3. “BTSOU 类软件”合理的架构模型（推测，非内部事实）

综合 2.1–2.4，可以给出三种可能并存的架构，按公开证据支持度排序：

### 模型 A：资源库规则聚合客户端（对 Windows BTSOU 证据最强）

```text
用户关键词
  → BTSOU 客户端（ResourceLibrary.ryx 规则 + 多线路开关）
  → 作者维护的资源库/线路（可能是站点页面、API、聚合索引或镜像）
  → 客户端解析 HTML/JSON、去重、过滤/排序
  → 展示磁力/ED2K/网址
  → 复制或交给迅雷/qBittorrent/云播
```

【合理推测】“更新资源库”= 从作者服务器拉取最新版规则/站点列表；规则里含 URL 模板、分页方式、结果选择器或正则、字段映射；“无法连接服务器”“资源库被河蟹”与这一推测一致。**但公开资料没有展示 `ryx` 文件格式，也没有抓包验证协议。**

### 模型 B：客户端调用私有云端索引 API

```text
用户关键词 → 客户端 → 厂商服务端搜索 API → 服务端 DHT 索引数据库 → 返回结果
```

【合理推测】如果某个 BTSOU 版本只有 17 MB、启动即搜、结果很多、又要求“正常网络/服务器连接”，那么“客户端瘦、服务端重”的私有 API 模式很可能参与其中。下载站没有公开 API 地址、鉴权方式或服务端规模，因此**不能确证是私有 API，也不能排除它**。

### 模型 C：客户端本地 DHT 嗅探 + 本地索引（对 BT Soul 宣传页证据最强，对 Windows BTSOU 证据弱）

```text
本机 DHT 节点持续收 get_peers/announce_peer
  → 提取 infohash → 本地 DB
  → BEP-9/ut_metadata 补名称、大小、文件列表
  → 本地 FTS/倒排检索
  → 展示结果 → 外部下载器下载
```

【合理推测】下载站描述的“节点预热 1–2 分钟”“晚间节点更多结果更多”“DHT 索引对泛词支持弱”都符合本地/近实时 DHT 抓取的特征。但这种架构要长期积累才有大索引量；单纯“预热两分钟”更像是接入某个已有索引或只做实时增量。

**综合判断**：

- “BTSOU 类软件搜索能力强”最可靠的解释是：**广覆盖的多源索引 + 持续更新的规则库 + 聚合去重/排序**，而不是某个秘密算法。
- 这些源背后**既可能是自建 DHT 索引，也可能是第三方/私有 API**，公开资料不足以区分具体软件。
- 对“是否需要中心服务器”的准确回答：**BT 下载本身不需要中心 tracker/服务器；BT 搜索通常需要中心化的索引/检索服务，或至少需要一个持续在线的爬虫集群。**纯单机 DHT 嗅探也能做，但数据量和体验完全不同。
- 内置下载：**Windows BTSOU 公开资料显示主要复制磁力/导入迅雷/转换种子，部分版本宣传云播或高速下载；BT Soul 页面明确说不内置下载器。**不能笼统说“BTSOU 内置下载器”。

---

## 4. MagnetSearch 现状对照：已经做了什么，缺什么

### 4.1 【本项目事实】已经做了的

| 能力 | 代码依据 | 现状评价 |
|---|---|---|
| DHT 混合爬虫 | `magent/dht/spider.py`：5 个 bootstrap 节点；`RoutingTable`（默认 4096，LRU）；被动收包 + 主动 `find_node`；在 `get_peers`/`announce_peer` 入包中 `_harvest(infohash)`；node ID 每 240s 轮换；`out_pps` 默认 150；`_seen` 上限 20 万。 | 与 BEP-5 的被动嗅探思路一致，也是 BEP-51 所说的传统 DHT indexing 路径。 |
| 元数据补全 | `magent/metadata.py`：`MetadataWorker` 用 libtorrent `upload_mode` 只取 metadata；`meta_concurrency=24`、`meta_timeout=90s`、`meta_attempts=2`；写回 name/size/files。 | 与 BEP-9 + libtorrent 官方推荐做法一致，方向正确。 |
| 本地索引与检索 | `magent/storage.py`：SQLite；FTS5 trigram/unicode61；`upsert_dht` 批量入库；`upsert_web` 合并站点结果；`save_metadata` 写元数据；`pending()` 作为元数据任务队列。 | 已有“DHT 索引库”雏形。 |
| 三线程管线 | `magent/pipeline.py`：Spider 线程 + DbWriter 线程 + MetadataWorker 线程 + stats 写盘；sink 队列 20000。 | 单机可运行，但规模上限明显。 |
| 多站点聚合 | `magent/sources/`：`apibay`、`zero_cili(0cili)`、`nyaa`、`dmhy`、`bitsearch`、`solid`、`knaben`、`yts`、`btsow` 等适配器；`HANDOFF.md` 记录“全部源一轮 24.2s / 249 条结果”。 | 与 Windows BTSOU 的“多资源库聚合”模型是同一类思路。 |
| 翻译桥与健康检查 | `HANDOFF.md`：中文查询经 MyMemory 转英文查 TPB；源健康检查、代理支持、熔断。 | 这是提升中文召回的实际工程手段。 |
| 内置下载 | 近几个 commit：`708b624 feat(v2): built-in magnet downloader + ed2k handoff to external client`，`config.py` 有 `download_dir` / `download_max_concurrent` / `download_seed_after_done`。 | 已经从“只搜索”扩展到“搜索 + 下载”，与部分 BTSOU 版本宣传形态接近。 |

### 4.2 【本项目事实 + 合理推测】关键差距

1. **索引规模差距最大**。`HANDOFF.md` 记录的库是 **779 条（760 条有名称），来源分布 bitsearch 428 / apibay 217 / nyaa 70 / 0cili 43 / dht 19 / manual 1**；而同类 BT 搜索引擎自述 **5000 万+**。这不是同一数量级。注意：779 是开发机演示库，不代表用户长期挂机后的上限，但足以说明当前没有积累出大规模 DHT 索引。
2. **爬虫仍是单机单实例**。`spider.py` 单线程、单 socket、IPv4；`routing_limit=4096`、`out_pps=150`、`_seen_cap=200000`。BEP-51 明确指出被动 `get_peers` 嗅探偏向“拥有大量独立 IP”的索引者；个人单机天然处于劣势。
3. **路由表不持久化**。`Spider.__init__` 每次 `os.urandom(20)`，没有把路由表写入磁盘；BEP-5 明确建议“routing table should be saved between invocations”。每次重启都重新 bootstrap，会显著拖慢冷启动积累。
4. **没有实现 BEP-51 `sample_infohashes` 主动采样**。这是最值得补的“同类搜索引擎级”能力：BEP-51 说单个节点可在数小时量级遍历 keyspace；libtorrent 2.1 也有 `dht_sample_infohashes()`。本项目目前只被动等别人发 `get_peers`，覆盖面取决于本机收到的流量。
5. **元数据命中率可能是隐形瓶颈**。当前 `meta_concurrency=24`、`meta_timeout=90s`、失败重试 2 次，单个 infohash 若无在线 peer 就取不到名称；`storage.pending()` 模型会把失败项留在队列里反复尝试。BEP-9 依赖在线 peer 提供 metadata，冷门/死种天然低命中。没有看到按 peer 来源、重试退避、批量 ut_metadata 请求优先级、失败原因分类的指标。
6. **国内节点/Routing Table 优化空间**。bootstrap 列表是国际通用节点（`router.bittorrent.com`、`dht.transmissionbt.com`、`router.utorrent.com`、`router.bitcomet.com`、`dht.libtorrent.org`）；没有国内 IP 段偏好、没有 IPv6、没有多端口/多身份并行、没有 NAT/公网可达性自检。`HANDOFF.md` 多次记录本机“直连被墙、需 Clash 代理”，搜索源层面已有代理支持，但 DHT 爬虫是否走代理/如何适配国内网络，在代码中没有看到对应处理。
7. **排序与新鲜度信号弱**。同类 BT 搜索引擎自述按做种健康度、热度、发布时间排序，并做 6 小时热门刷新；本项目 DHT 侧 `storage.py` 有 `seeders`/`added` 字段，但 DHT 爬虫本身主要采 infohash，没有持续做 peer 数/seeders 的主动探测；站点结果里的 health 信号与本地 DHT 记录也没有统一成排序模型。
8. **站点聚合的现实瓶颈不是代码，而是源可达性**。`RESEARCH_v2_search_quality.md` 与 `HANDOFF.md` 已记录：默认启用 9 源中有 6 源需代理，无代理时 0 贡献；BTSOW 搜索页恒空、磁力猫/磁力狗域名死亡、老王/SkrBT 被 CF 挡住。单纯“再加适配器”收益有限。

---

## 5. 具体可执行建议

### 5.1 P0：先让现有 DHT 索引“不丢、能持久化、可观测”

| 建议 | 具体改动 | 验收指标 |
|---|---|---|
| 路由表持久化 | 把 `RoutingTable._nodes` 序列化到 `data/routing_table.json`（或 SQLite 表），启动时加载、定期保存、退出时保存；保存 IP+port+node_id+last_seen，过滤明显过期项。BEP-5 明确建议跨启动保存。 | 重启后 5 分钟内 `stats["nodes"]` 恢复到重启前的 50% 以上；不再每次从 0 bootstrap。 |
| 暴露规模指标 | 在 stats 中增加 `dht_table_size`、`seen_cap`、`infohashes_per_hour`、`meta_ok/meta_fail/meta_pending`、`named_ratio`、`db_total_dht`。 | UI/CLI 能看到“每小时新增 infohash 数”和“有名称比例”，而不是只有累计 recv/sent。 |
| 元数据命中率看板 | 按失败原因统计：`no_peer`/`timeout`/`metadata_invalid`/`no_dht`；记录每个 hash 的 attempts 与 last_attempt。 | 能回答“为什么 DHT 抓了 N 个但只有 M 个有名字”。 |
| 调整 `_seen_cap` 与队列容量 | 当前 20 万去重集合清空后会导致重复入库尝试；可按磁盘库已存在 hash 做 Bloom/SQLite 查重，避免内存清空后重复消费。 | 重复 infohash 进入 sink 的比例下降。 |

### 5.2 P1：引入 BEP-51 主动采样（最接近“BTSOU 类搜索引擎”的一步）

1. 在 `magent/dht/` 新增采样器，使用 libtorrent 2.1 的 `session.dht_sample_infohashes(endpoint, target)`，或直接实现 KRPC `sample_infohashes`（BEP-51 报文格式）。
2. 用 XOR 距离对 `sample_infohashes` 返回的 `nodes` 做 keyspace 遍历；按响应里的 `interval`（≤21600s）对同一节点退避，避免无效轮询。
3. 把 `samples` 里的 20 字节 hash 统一转 hex，复用现有 `sink → upsert_dht → pending → MetadataWorker` 管线。
4. 先做“单进程 + 多个 node ID/target 任务”的保守版本，不要一开始就并发几百个 UDP socket。

**预期收益**：从“等别人 announce 给你”变成“主动向 DHT 节点索取样本”。BEP-51 原文称单个节点可在数小时量级 survey 整个 DHT；这是公开协议层最接近“搜索引擎级索引”的升级路径。

**风险**：这是 Draft BEP，不是所有节点都支持；响应需按 `interval` 尊重退避；过量请求可能污染/滥用 DHT，应避免伪造 node ID 和高频轰炸。

### 5.3 P1：提高 infohash → name 的命中率

- **优先级调度**：`storage.pending()` 目前按 attempts 取任务；建议按“最近被 DHT 再次看到 / 来自站点结果 / 用户手动导入 / 热门关键词命中”提高优先级，而不是平均分配 24 个槽位给老冷门 hash。
- **延长/动态超时**：热门资源 90s 通常够；冷门资源可阶梯式 `30s → 120s → 300s`，并设总尝试上限，避免永久占用槽位。
- **多来源 metadata**：站点适配器返回的 `dn`/`name` 已经在 `upsert_web` 里写入；可增加从 tracker/MSE/已知 torrent 索引 API 补全名称的可插拔接口，但必须按来源标注可信度，避免假名字覆盖。
- **批量度量**：统计 `meta_ok / (meta_ok + meta_fail)` 随时间变化；目标先做到“DHT 来源中有名称比例 > 50%”（当前演示库 DHT 19 条中有名称比例很低，仅作基线，不代表长期上限）。

### 5.4 P2：扩大爬虫规模与国内路由优化

- **多实例/多身份**：把 `Spider` 做成可配置多个实例（不同 node_id、不同 UDP port、独立 routing table，共享 sink/DB）。先从 1 → 4 个实例做 A/B，观察 `infohashes_per_hour` 是否近线性增长。
- **路由表升级**：当前是简化 LRU，不是标准 Kademlia k-bucket。长期可换成按 XOR 前缀分桶，保留每桶 8 个活跃节点，并优先替换不响应的旧节点。
- **持久化 + 活跃度探测**：定期 ping 表中节点，剔除无响应节点；记录 `last_seen`，避免把死节点当活跃路由。
- **国内网络适配**：
  - 先实测 `router.bitcomet.com` 等节点的国内可达性与响应率，按实测结果排序 bootstrap。
  - 增加可选的节点来源：用户导入的 `nodes` 文件、运行中的 libtorrent session DHT 状态、局域网 LSD（注意隐私影响）。
  - 对 DHT 爬虫单独提供代理/出口策略时要非常谨慎：标准 KRPC 的 `announce_peer` 有 IP 校验，代理可能让 node 地址与源 IP 不一致；优先做“可达性探测 + 多节点”，不要盲目把 UDP 全塞进 HTTP 代理。
- **IPv6**：BEP-5 有 `nodes6`；作为后续阶段，不要和 P0/P1 混在一起。

### 5.5 P2：搜索质量与排序向“BT 搜索引擎”看齐

- **统一健康信号**：把站点源返回的 `seeders/leechers/added` 和本地 DHT 的重复观测次数合并成 `health_score`，排序时优先展示近期有 DHT 活动或站点报告有种子的结果。
- **多语言检索**：保留现有 MyMemory 中→英桥；对文件名做标准化（去广告前缀、常见 1080p/4K 标记、语言标签），并用 FTS5 trigram 处理中文子串。`HANDOFF.md` 已记录“中文查询必须翻译，中文无匹配时 TPB 会退化返回最新列表”，相关性过滤要保留。
- **死链过滤**：对 `seeders=0` 且长期无 DHT 复现的条目降权，而不是删除——DHT 观测有延迟，误删会损害召回。
- **规则化资源管理**：借鉴 BTSOU 的 `ResourceLibrary.ryx` 思路，把本项目的源列表、启用状态、代理需求、URL 模板、解析规则抽成可更新的 JSON/YAML 规则包。这样“更新资源库”不必改代码，也能快速应对站点改版/域名迁移。注意只放公开配置，不引入不可信远程代码执行。

### 5.6 现实预期：个人单机 vs 云端服务

| 路线 | 可达效果 | 关键约束 |
|---|---|---|
| **个人单机长期挂机，当前架构（被动 DHT + 24 并发 metadata）** | 适合“增量补充”和“站外冷门 hash 兜底”；从零开始几周内达到几十万级 hash 有机会，但有名称比例受 metadata 命中率限制。 | 单一公网 IP、单一路由表、`out_pps=150`、无 BEP-51；BEP-51 明确指出被动嗅探偏向多 IP 索引者。 |
| **个人单机 + 路由表持久化 + BEP-51 + 多实例** | 从“玩具级”提升到“可用自建索引”；数小时级遍历 keyspace 的描述来自 BEP-51 设计目标，但实际速率受节点支持率、网络、退避影响。 | 磁盘/SQLite 规模、FTS 查询性能、DHT 礼貌性；需要长期运行。 |
| **云端多台爬虫 + 中心索引 + 6h 元数据刷新** | 才可能接近同类搜索引擎自述的千万/5000 万级索引、300ms 搜索、多维筛选。 | 成本、运维、IP 信誉、版权/合规风险。BTSU 的公开架构就是这种分工。 |
| **纯聚合客户端（BTSOU 模型 A）** | 结果多、启动快、工程成本最低。 | 依赖外部资源库/线路的存活与更新；本项目已经做过，瓶颈是源站反爬和代理，不是适配器数量。 |

**务实路线建议**：不要承诺“单机复刻 BTSOU 全网搜索”。更现实的目标是：

1. 先把现有 DHT 管线做成**稳定、持久化、可观测**的增量索引；
2. 加 BEP-51 主动采样，把 DHT 来源从 19 条级演示规模推进到十万/百万级候选 hash；
3. 用站点聚合负责“立刻available的结果”，用本地 DHT 负责“补充与去重/交叉验证”；
4. 如果用户愿意部署云端多节点，再讨论千万级索引与中心服务架构。

---

## 6. 可以直接借鉴 vs 不应照搬

### 可以借鉴

- **多资源库/多线路策略**：对应本项目 `sources/` + “更新资源库”规则包，BTSOU 公开资料证实这条路线有效。
- **持续运行的 DHT 爬虫 + 中心索引**：对应本项目 `spider.py` + `storage.py`；BTSU 开源实现和多个 BT 搜索引擎自述都采用该范式。
- **BEP-51 主动采样**：同类搜索引擎级索引的关键协议，本项目目前缺失。
- **ut_metadata/upload_mode 只取元数据**：本项目已经做对。
- **排序/筛选维度**：做种数、文件大小、收录时间、热度、多语言分词——同类网站公开自述与本项目 `HANDOFF.md` 的中文翻译实践可以结合。
- **结果去重 + 精准匹配开关**：BTSOU 论坛帖明确建议“精准匹配”，本项目已有 FTS/相关性过滤，可暴露给用户。

### 不应照搬/需要警惕

- **不要假设 BTSOU 是纯本地 DHT**：公开证据指向“资源库聚合 + 可能云端 API”。
- **不要复刻私有 API**：没有公开接口/授权，且不可持续；应优先公开协议（BEP-5/9/51）和自有索引。
- **不要为了结果数量牺牲相关性**：BTSOU 用户自己都建议开精准匹配；本项目 `RESEARCH_v2_search_quality.md` 也指出无代理源静默 0 贡献、中文无匹配时 TPB 返回最新列表导致“结果多但不准”。
- **不要无节制发包/伪造 node ID**：BEP-51 明确批评 spoofing 与路由表污染；DHT 是公共基础设施。
- **合规边界**：只索引公开元数据、不托管文件、不提供版权内容下载；保留投诉/过滤机制，这是同类网站自述的生存底线。

---

## 7. 结论摘要

1. **BTSOU（Windows）不是一个已被公开证实的“本地 DHT 全网搜索神器”**。公开资料支持的主要画像是：多资源库/多线路聚合客户端，靠 `ResourceLibrary.ryx` 规则与作者服务器更新资源库；它不自带资源，结果导向外部下载器/云播。
2. **“不需要种子、直接搜全网”的技术基础是 DHT 上的 infohash 流动 + 搜索引擎自己的中心索引**：BEP-5 提供 infohash 观察机制，BEP-9 提供 metadata 反查，BEP-51 提供高效 keyspace 采样；终端搜索体验几乎总是由中心数据库/API 提供。
3. **BTSOU 是否使用私有云端 API：无法从公开资料确证，但“瘦客户端 + 服务器资源库/线路”的模式与公开 FAQ 高度一致**。不能把推测写成事实。
4. **本项目已经走在同一条路上**：DHT 爬虫、libtorrent 元数据抓取、SQLite/FTS 索引、站点聚合、代理与健康检查、内置下载都已具备。
5. **真正缺的是规模与效率**：持久化路由表、BEP-51 主动采样、多实例/多身份、元数据命中率优化、健康度排序、可更新规则包。
6. **现实预期**：单机长期挂机可以做“可用的增量索引”，但千万/5000 万级、300ms 搜索、6 小时全网刷新属于云端服务目标；不要用一个个人 Python 工具去对标整个搜索引擎集群。

---

## 8. 参考来源

### BTSOU / 同类软件公开资料

- 脚本之家，BTSOU v26.11.05.01 介绍（资源库、`ResourceLibrary.ryx`、更新资源库、无法连接服务器）：https://jb51.net/softs/851423.html
- 游侠网，BTSOU 软件介绍（多线路、切换搜索源、复制磁力下载）：https://soft.ali213.net/down/27955.html
- 数码之家，BTSOU_V23.05.08 帖子（本地 BT 搜索、集合多家资源库、精准匹配）：https://www.mydigit.cn/thread-405055-1-1.html
- 289手游网，BT Soul v1.0 DHT 磁力索引版介绍（DHT 节点预热、不能离线、不内置下载器）：https://m.289.com/azrj/614360.html
- GitCode 博客，BTSOU 指南（AIGC 内容，仅作旁证，权威性低）：https://blog.gitcode.com/710f5d13aa0f372155e7fe2e05799ee8.html
- btsousuoyinqing.cn/about/，“bt搜索引擎”自述（DHT 爬虫、5000 万索引、24h/6h 更新、300ms、只索引元数据）：https://btsousuoyinqing.cn/about/
- GitHub `Robinsir/BTSOW`（Electron+Vue 的 BTSOW 站点爬虫）：https://github.com/Robinsir/BTSOW
- GitHub `peitaosu/BTSU`（p2pspider + Django + Transmission 的公开 DHT 索引样板）：https://github.com/peitaosu/BTSU

### 协议与官方文档

- BEP-5: DHT Protocol（KRPC、find_node/get_peers/announce_peer、路由表持久化建议）：https://www.bittorrent.org/beps/bep_0005.html
- BEP-9: Extension for Peers to Send Metadata Files（ut_metadata）：https://www.bittorrent.org/beps/bep_0009.html
- BEP-51: DHT Infohash Indexing（被动观察 get_peers 的局限、sample_infohashes、数小时 survey、专门索引者通过 Web 服务提供）：https://www.bittorrent.org/beps/bep_0051.html
- libtorrent Session 参考（upload_mode 只取 metadata、dht_sample_infohashes）：https://www.libtorrent.org/reference-Session.html

### 本仓库依据

- `I:/orcabot/magent/angelfish/magent/dht/spider.py`
- `I:/orcabot/magent/angelfish/magent/metadata.py`
- `I:/orcabot/magent/angelfish/magent/storage.py`
- `I:/orcabot/magent/angelfish/magent/pipeline.py`
- `I:/orcabot/magent/angelfish/magent/config.py`
- `I:/orcabot/magent/angelfish/magent/sources/btsow.py`
- `I:/orcabot/magent/angelfish/HANDOFF.md`（尤其“BTSOU 类软件的中文搜索能力来自自建 DHT 索引 + 私有 API——本项目的爬虫就是同思路”一句：本报告把它视为**历史判断/待验证假设**，而不是已证实事实）
- `I:/orcabot/magent/angelfish/RESEARCH_v2_search_quality.md`
