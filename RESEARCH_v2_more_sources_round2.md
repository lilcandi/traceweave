# v2.0 搜索源调研 · 第二轮：更多真实可用源 + 结果量结构性诊断

> 调研日期：2026-12-21。调研方式：**联网发现候选（GitHub API / WebSearch / 官方 README）＋ 本机对 35+ 个新候选逐一真实发 HTTP 请求**（系统 Python 3.12.10 / urllib / curl_cffi Chrome 指纹）；解析响应中的 40 位 hex 与 32 位 base32 infohash，区分「HTTP 200 真有 infohash」与「HTTP 200 恒空」。
>
> **已排除第一轮测过的站**：apibay、torrents-csv、animegarden、eztv.re、nyaa.net、knaben、bitsearch、btgoogle、btdig、bt4g、1337x、torrentgalaxy、nyaa.si、sukebei、mikan、dmhy、yts、solidtorrents、btsow、btdb、cilisousuo、anibt、uindex、torrentseeker、磁力星球、ccmoka、limetorrents、zooqle、torlock、kickass、extratorrent、torrentz2、glodls、yourbittorrent、torrentdownloads、rutracker、blutopia、beyond-hd 等，本轮**不重复测试**（仅对 `eztv` 换了新域、对 `animegarden` 挖了新端点，属于新增目标）。
>
> **本机网络前提**：代理 `http://127.0.0.1:7897` 本轮复测仍**未监听**（TCP connect 超时，非连接拒绝；`base._proxy_ok()` 会判死并自动降级直连）。所有「实测可用」均指**直连**；curl_cffi 仅用于 TLS 指纹站点，不走代理。
>
> **证据分级**：✅ 真拿到 infohash / ❌ 实测失败 / ⚠️ HTTP 200 但无真实结果。只有 ✅ 进入推荐清单。

---

## 0. 结论摘要（先看这里）

1. **只找到 2 个真正的新站可推荐接入**（直连能拿到 40 位 infohash、与现有源独立）：
   - **AnimeTosho**（`feed.animetosho.net/json`）：动漫聚合 JSON，`one piece` 75 条、`三体` 18 条，字段直出 `info_hash` 40 hex，与 AnimeGarden 样本 **0 重叠**（188 vs 75 条哈希集合交集为 0）。复杂度小，优先接入。
   - **EZTV 新域 `eztvx.to`**（`get-torrents` JSON）：第一轮推荐的 EZTV **实际尚未接入**（`SOURCES` 仍只有 14 个源，无 EztvSource）；本轮找到响应更快的 `eztvx.to`（2.28s，第一轮测的 `eztv.re` 需 4–9s），`limit=50` 有效。**需 curl_cffi**，且 `search=` 参数无效，只能「最新流 + 本地过滤」。
2. **第 3 个「可接入项」是已有源的能力扩展，不是新站**：**AnimeGarden 分页（`page` / `pageSize`）实测可用且第一轮未验证**——`one piece` 首轮 `pageSize=500` 一次返回 500 行（279 个唯一 infohash），`page=2/3` 各 100 条且与第 1 页 0 重叠，API 明确返回 `pagination.complete=false`。现有 `AnimeGardenSource` 写死 `supports_more=False`，是**目前最大的单点结果量损失**。
3. **另有一个零成本的提升项**：把 `nyaa.net` 作为 `NyaaSource` 的直连镜像（第一轮已建议但**未实施**）。本轮复测 `one piece` 拿到 75 条，`ubuntu` 1 条，但 `三体` 连续 3 次超时——必须保持双镜像竞速，不能独占。
4. **公开 Tracker scrape 不适合做搜索源，只适合做热度/可用性数据源**：UDP `tracker.opentrackr.org:1337` 实测 connect+scrape 成功（0.41s 返回 `(seeders=35, completed=195, leechers=1)`，支持批量 infohash），但**scrape 必须先知道 infohash，不能按关键词搜索**；HTTP scrape 端点返回 410 Gone，其余 3 个 Tracker UDP 超时。结论：不能增加结果条数，只可给已有结果补准确做种数。
5. **「搜一个词仍只有一两百条」是结构性叠加，不是单纯源不够**：默认 UI 只显示 **200 条**（`_result_limit=200`）；需代理的 6 个源在 `select(ALL)` 时被**整体排除**；自动补抓只对 `supports_more=True` 的 4 个源生效且每源首轮都很小（csv 25、0cili 30 详情、heimabo 10 详情）；本地库只合并历史抓到的结果，不会凭空造新结果。实测 `三体` 在直连可触达的全部索引里去重后约 80 条——**这个词本身就没有 1000 条**。

---

## 1. 候选发现与实测总表

字段：`直连` = 无代理；`h40` = 响应中 40 位 hex infohash 数（去重、剔除挑战 token）；`b32` = 32 位 base32 btih 数。

### 1.1 拿到真 infohash 的新候选（✅）

| # | 站点 / 接口 | URL | 类型 | 直连实测 | 结果数 | 字段结构 |
|---|---|---|---|---|---|---|
| 1 | **AnimeTosho JSON** | `https://feed.animetosho.net/json?q={q}&page=1` | JSON 数组 | ✅ 1.75–4.09s（偶发超时 1/3） | `one piece` 75，`三体` 18，`ubuntu` 0 | `info_hash`(40hex 大写)、`magnet_uri`、`title`、`total_size`、`seeders`/`leechers`、`timestamp`、`article_title`、`article_url`、`nyaa_id`、`anidb_aid` |
| 2 | **Eztvx.to API（新域）** | `https://eztvx.to/api/get-torrents?limit=50&page=1` | JSON | ⚠️ 需 curl_cffi Chrome 指纹，2.28s（urllib 握手超时）；`limit=100` 超时 | 20/页（`limit=50` 成功 50 条） | `hash`(40hex)、`title`、`filename`、`magnet_url`、`size_bytes`(字符串)、`seeds`/`peers`、`date_released_unix`、`imdb_id` |
| 3 | **AnimeGarden 分页端点**（已有源的新能力） | `https://api.animes.garden/resources?keyword={q}&page={N}&pageSize={M}` | JSON | ✅ 单次 500 行 1.8–13s，超时率约 1/4；`?page=1&pageSize=1` 健康检 5/5 成功 | `one piece` 500 行/279 唯一（pageSize=500）；page=2/3 各 100 条且 0 重叠 | 同现有适配器：`resources[].magnet`(base32/hex)、`title`、`size`、`createdAt`、`provider`、`pagination{page,pageSize,complete}` |

### 1.2 实测失败 / 200 恒空的新候选（❌ / ⚠️，不含第一轮已测站）

| # | 候选 | URL | 实测结果 | 判定 |
|---|---|---|---|---|
| 4 | YourBittorrent 官方 API | `yourbittorrent.com/api/search.json?q=ubuntu&limit=20` | 直连 24s 超时；Chrome 指纹 10s 超时 | ❌ 本机不可达（第一轮测的是主站搜索页，本轮测的是官方 API） |
| 5 | YourBittorrent2 API | `yourbittorrent2.com/api/search.json?q=ubuntu&limit=20` | 直连 24s 超时；Chrome 指纹 10s 超时 | ❌ |
| 6 | SubsPlease 搜索 API | `subsplease.org/api/?f=search&q=ubuntu` | **HTTP 200 但 body 长度 0**（urllib 与 curl_cffi 均如此）；`f=search` 无 q 也是空 | ⚠️ 200 恒空，不接 |
| 7 | SubsPlease latest API | `subsplease.org/api/?f=latest&tz=UTC` | HTTP 200，57KB，20 条，字段含 `downloads[].magnet`（base32） | ⚠️ 真有 infohash 但**只能最新流、不接受关键词**，与 EZTV 同类但结果量仅 20 条/次，不推荐 |
| 8 | TokyoTosho | `www.tokyo-tosho.net/rss?q=ubuntu` | DNS 失败；`www.tokyo-tosho.net` 404 | ❌ |
| 9 | Bangumi.moe | `bangumi.moe/api/torrent/search`、`/rss/tag/ubuntu` | 直连 16s 超时 | ❌ |
| 10 | Libgen 新域 | `libgen.la/json.php?object=libgen&q=ubuntu` | 直连 24s 超时；Chrome 指纹 10s 超时 | ❌ 且是电子书，非 BT 索引 |
| 11 | Ext.to | `ext.to/search?q=ubuntu` | 直连 403；Chrome 指纹 10s 超时 | ❌ |
| 12 | TorrentFunk | `www.torrentfunk.com/all/torrents/ubuntu.html` | 直连 20s 超时；Chrome 指纹 10s 超时。其 Torznab API 需 key | ❌ |
| 13 | TheRARBG | `therarbg.to/?s=ubuntu` | **HTTP 200，144KB，0 个 h40** | ⚠️ 200 恒空 |
| 14 | TorrentGalaxy.one | `torrentgalaxy.one/torrents.php?search=ubuntu` | 直连/Chrome 均超时 | ❌（第一轮测 `.to`，本轮测 `.one`） |
| 15 | MagnetDL | `www.magnetdl.com/ubuntu/` | 直连/Chrome 均超时 | ❌（第一轮未测） |
| 16 | TorrentProject | `torrentproject.se/?s=ubuntu&out=json` | 直连 read timeout，Chrome 指纹收到 23KB 后超时 | ❌ |
| 17 | TorAPI 公共端 | `api.torapi.org/search?q=ubuntu` | DNS 失败（项目只提供自托管，无公共实例） | ❌ |
| 18 | Kickass 新域 | `kickasstorrents.to/search/ubuntu/` | 直连/Chrome 均超时 | ❌ |
| 19 | Torlock 新域 | `www.torlock.com/all/torrents/ubuntu.html` | 直连/Chrome 均超时 | ❌ |
| 20 | LimeTorrents 新域 | `www.limetorrents.fun/search/all/ubuntu/` | 直连/Chrome 均超时 | ❌ |
| 21 | Torrents-CSV 备用域 | `torrents-csv.xyz`、`api.torrents-csv.com`、`torrents-csv.codeberg.page` | DNS 失败 / 404 | ❌ 官方域仍唯一可用 |
| 22 | BTDigg | `btdigg.org/search?q=ubuntu` | 连接被拒（WinError 10061） | ❌ |
| 23 | DHTSearch 公共端 | `dhtsearch.org/api/search?q=ubuntu` | DNS 失败 | ❌ 仅自托管 |
| 24 | 1337xx.to | `1337xx.to/search/ubuntu/1/` | TLS 握手 8.69s 超时 | ❌ 新一轮镜像也死 |
| 25 | PanSou 公共实例 | `pansou.app/api/search?kw=ubuntu&res=merge` | **HTTP 200，69B，`{"code":0,"data":{"total":0,"merged_by_type":{}}}`**；`三体` 同为空；健康检显示 10 插件在册但查询恒 0 | ⚠️ 200 恒空，不接（详见 §2） |
| 26 | PanSou 其他域 | `pansou.eu.org`、`pansou.xyz`、`pansou.cc` | DNS 失败 / 404 / 超时 | ❌ |
| 27 | torrent-search-mcp 公共实例 | `torrent-search-mcp.vercel.app`、`torrent-search-api.onrender.com`、`api.torrent-search.net` | 超时 / 404 Not Found / DNS 失败 | ❌ 该项目设计为**自托管**，无公共实例 |
| 28 | AnimeGarden 镜像 | `garden.onekuma.cn/api/resources?keyword=ubuntu` | 直连 10s 超时 | ❌ 官方域仍唯一可用 |
| 29 | APIBay 镜像 | `apibay.cat/q.php?q=ubuntu` | DNS 失败 | ❌ |
| 30 | TPB 主域 API | `thepiratebay.org/q.php?q=ubuntu` | 直连 16s 超时 | ❌ apibay 才是可用端 |
| 31 | BTSOW 活域 | `tellme.pw/bts`（门户）、`btsow.live/search/ubuntu` | 403 / 20s 超时；`btsow.tv` DNS 失败 | ❌ 确认已死（第一轮测 `.com/.icu`） |
| 32 | EZTV 旧域 | `eztvx.to/api/get-torrents` urllib、`eztv.re/api/get-torrents?limit=100` | 前者 urllib 握手超时；后者 curl_cffi 11.72s 才返回 100 条 | ⚠️ 新域 `eztvx.to` 更快（见 #2） |
| 33 | AnimeTosho RSS | `feed.animetosho.net/rss?q=ubuntu` | HTTP 200 但 432B、0 `<item>` | ⚠️ JSON 端才有结果 |
| 34 | 公开 Tracker HTTP scrape | `tracker.opentrackr.org/scrape?info_hash=…` | **410 Gone**；`tracker.openbittorrent.com:443` SSL EOF、`:80` 403 | ❌ HTTP scrape 已关闭 |
| 35 | 公开 Tracker UDP scrape | `udp://tracker.opentrackr.org:1337` | ✅ connect 0.19s；scrape 0.41s 返回 `(35,195,1)`；批量 2 个 hash 返回 32B | ✅ 可用但**只能查热度**（见 §2.3） |
| 36 | 其他 UDP Tracker | `tracker.torrent.eu.org`、`open.stealth.si`、`tracker.openbittorrent.com` | 均 3s 超时 | ❌ |

> 合计 **36 个新候选**（不含第一轮已测站），其中拿到真 infohash 的 3 个（其中 1 个是已有站的新端点）、Tracker scrape 1 个（非搜索源）。

---

## 2. 实测细节与「HTTP 200 但恒空」辨析

### 2.1 真结果判据

- **AnimeTosho**：`info_hash` 字段直出 40 位 hex（大写，需 `.lower()`）；`magnet_uri` 也含同一 btih。样本 `one piece`：`[HatSubs] One Piece 989-1000 (BD 1080p 10-bit)` / `57dfe3bec0…`，`article_title=nBT`；`三体`：`Three Body Problem (三体) [Web.4k.HEVC.8bit.AAC] - 01-15 batch` / `7DE33B7B…`。
- **Eztvx.to**：`hash` 字段 40 位 hex；`search=ubuntu` 与 `search=one piece` 返回的仍是最新剧集（`Watch What Happens Live…`、`Sister Wives…`），**确认搜索参数无效**。`page=2` 返回全新剧集、`limit=50` 成功 50 条。
- **AnimeGarden 分页**：`page` 从 1 起、`pageSize` 实测 10/100/500 均生效；`page=3` 与 `page=1` 的 100 条哈希集合交集为 0；`pagination.complete=false` 表示还有更多。

### 2.2 200 但恒空的陷阱

- **PanSou**（`pansou.app`）：健康检 `/api/health` 返回 200、列出 10 个插件和 70+ 个 TG 频道，看起来很像可用源；但 `/api/search?kw=ubuntu&res=merge` 和 `?kw=三体` 都返回 `total:0`。**不要被健康检骗了**——它是网盘/TG 资源搜索，结果里通常根本没有 BT infohash，不适合本项目。
- **SubsPlease**：`f=search` 返回 200 + 0 字节 body；但 `f=latest` 返回 20 条含 base32 magnet 的 JSON。若朴素接入 `search`，会把它误判为「0 结果」而不是「接口不支持搜索」。
- **TheRARBG**：200 + 144KB HTML 但 0 infohash（首页式落地页，非搜索结果）。
- **AnimeTosho RSS**：200 但 432B 空壳；JSON 端才有数据。

### 2.3 Tracker scrape 的定位（明确不是搜索源）

- UDP BEP 15 握手流程实测可用：connect（16B）→ scrape（`action=2` + 20B/hash），实测返回 `seeders=35, completed=195, leechers=1`，批量 2 个 hash 也正常。
- 但 scrape 协议**输入必须是 infohash**，无法按关键词检索；因此它**不能增加结果条数**，只能给已有结果补真实 swarm 数据。
- 结论：若要做，作为「结果热度/可用性增强」独立于搜索源；本次**不推荐接入为搜索源**。注意频繁 scrape 可能被 Tracker 封 IP，且本项目已有 DHT 元数据抓取链路，重复建设收益低。

### 2.4 跨索引重叠度（实测 sample，infohash 归一化后）

| 关键词 | APIBay (100) | Torrents-CSV (25) | AnimeGarden (55) | AnimeTosho (75) | 并集 |
|---|---|---|---|---|---|
| one piece | 100 | 25 | 55 | 75 | ap∩csv=1，ap∩ag=0，csv∩ag=0，at∩ag=0，at∩csv=1 |
| ubuntu | 100 | 25 | 55（2 条真命中） | 0 | ap∩csv=12，其余 0 |
| 三体 | 100 条中 **0 条标题相关**（退化成最新列表） | 25（全相关） | 42（全相关） | 18（全相关） | 三者近似完全独立 |

> 这说明：**新源确实能带来独立结果**，但中文垂类资源总量本来就有限；`三体` 在直连可触达的 4 个索引里去重后约 80 条，接再多站也不会变成 1000 条。

---

## 3. 推荐接入清单

> 如实说明：严格意义上的「全新可接入站」只有 **AnimeTosho** 和 **Eztvx.to** 两个；第 3、4 项是**已有源的能力补齐**（第一轮提过但未落地），单列是因为它们对结果量的边际收益比新增一个死站更大。凑不满 3 个全新站的原因是：本轮 36 个新候选里，绝大多数要么被墙超时、要么 200 恒空、要么根本不给 infohash（网盘/TG 站）。

### 3.1 P0 — AnimeTosho（新源，小复杂度）

- **adapter id / 类名**：`animetosho` / `AnimeToshoSource`
- **URL**：`https://feed.animetosho.net/json?q={urlencode(q)}&page=1`（`?page=N` 翻页，第一轮未验证深分页——本轮 `page=2/3` 连续超时，建议 `supports_more=False` 起步，靠 `pageSize` 不可控则只取第一页）
- **请求**：普通 urllib 即可，无需代理/无需 curl_cffi；建议套基类重试或 2 次尝试（实测约 1/3 概率超时）
- **响应结构**：**顶层就是 JSON 数组**，不是 `{"items":…}`；单条字段见 §1.1
- **字段映射**：`info_hash`（40 位大写 hex → `.lower()`）→ `infohash`；`title` → `name`；`total_size` → `total_size`；`seeders` → `seeders`；`timestamp` → `added`；`article_title` 可放 `via`
- **infohash 提取**：字段直出，无需正则；防御性校验 `len==40 and re.fullmatch(r'[0-9a-fA-F]{40}', ih)`，排除全 0
- **分页**：`page=N` 语义存在但本机不稳定；起步 `supports_more=False`，只取第 1 页（75 条/词）
- **类属性建议**：`id="animetosho"`, `name="AnimeTosho (动漫聚合)"`, `need_proxy=False`, `probe_url="https://feed.animetosho.net/rss?q=ubuntu"`（RSS 端点更轻、5/5 可达），`probe_marker="<rss"`, `search_budget=20.0`
- **复杂度**：小（约 50 行，照抄 `solid.py` 的字段改名版 + 顶层数组解析）
- **代理/指纹**：无需代理，无需 Chrome 指纹
- **重叠度**：与 AnimeGarden 0 重叠（188 vs 75 哈希集合交集 0）、与 APIBay 0 重叠、与 Torrents-CSV `one piece` 0 重叠（`ubuntu` 0）。**是真新增索引**

### 3.2 P1 — Eztvx.to / EZTV（新源，中复杂度，第一轮推荐但未落地）

- **adapter id / 类名**：`eztv` / `EztvSource`
- **URL**：`https://eztvx.to/api/get-torrents?limit=50&page={N}`；`limit=50` 实测 4.36s 成功，`limit=100` 与 `eztv.re` 的 100 条都要等 12–20s，建议 50
- **请求**：**必须 curl_cffi**（`cffi.get(url, impersonate="chrome", timeout=12)`）；项目系统 Python 已装 curl_cffi 0.16.3，但 `javdb.py` 已有 urllib→cffi 回退范式可照抄
- **响应结构**：见 §1.1；`{"torrents_count":1114292,"limit":50,"page":1,"torrents":[…]}`
- **字段映射**：`hash` → infohash；`title`（或 `filename`）→ name；`size_bytes` 是**字符串数字**用 `to_int`；`seeds` → seeders；`date_released_unix` → added
- **infohash 提取**：字段直出；`magnet_url` 作兜底
- **分页**：`page=N` 有效且各页全新；`search=`/`query=` 参数**无效**（实测返回最新剧集）。`search()` 应抓最新 50 条后按标题子串本地过滤（可复用 `apibay._relevant`）。冷门/老剧集搜不到，必须如实标注
- **类属性建议**：`id="eztv"`, `name="EZTV (剧集)"`, `need_proxy=False`, `probe_url="https://eztvx.to/api/get-torrents?limit=1"`, `probe_marker='"torrents"'`, `search_budget=20.0`
- **复杂度**：中（curl_cffi 依赖 + 本地过滤 + 可选分页），约 70–90 行
- **代理/指纹**：无需代理，**需 Chrome TLS 指纹**（urllib 握手超时）
- **重叠度**：剧集垂类，与 YTS（电影）互补；与通用源有部分重叠但 `hash` 独立

### 3.3 P0（能力补齐）— AnimeGarden 开启分页（已有源，小改动）

- **现状**：现有 `AnimeGardenSource` 写死 `supports_more=False`，默认 URL 不带 `pageSize`，首轮只拿 100 条（`pageSize` 默认 100）
- **实测**：`pageSize=500` 一次返回 500 行（279 唯一 hash，2s 左右）；`page=2/3` 各 100 条且与第 1 页 0 重叠；`pagination.complete=false` 可判是否到底
- **改动要点**：
  - `search()` URL 加 `&pageSize=500`（或按配置取 100–500；注意 500 条有 45% 重复哈希，入库前按 infohash 去重）
  - `supports_more=True`, `initial_pages=1`, `more_rounds=4`，`search_more(query, page)` 用 `page={page+1}&pageSize=500`
  - `probe` 建议改用 `?page=1&pageSize=1`（5/5 成功、<3s），比现在 `?keyword=test`（4/5 成功、最慢 13s）稳定得多
  - 注意现有 100 条上限在 `parse_rows()` 里 `if len(out) >= 100: break`，**要同步放开**
- **复杂度**：小（约 15 行改动）；**收益**：`one piece` 从 100 → 500+ 条，是目前单点收益最大的改动

### 3.4 P3（零成本补齐）— NyaaSource 增加 `nyaa.net` 直连镜像

- 第一轮已建议但**未实施**（`nyaa.py` 仍只写 `https://nyaa.si`）。本轮复测 `nyaa.net`：RSS `one piece` 75 条 75 个 infohash，`ubuntu` 1 条，`三体` 连续 3 次超时（不稳定）
- 改动：`MIRRORS = ("https://nyaa.si", "https://nyaa.net")`，用 `race_mirrors` 并发首胜；不要改 `need_proxy=False` 独占，否则无代理用户遇到超时会 0 结果
- 复杂度：小（约 10 行）

### 3.5 不推荐接入但值得知道的

- **SubsPlease latest**：20 条/次最新流，有 base32 magnet，但无搜索、量太小；若做「最新番剧」小组件可考虑，不作为搜索源
- **Tracker scrape**：只做热度增强，不做搜索源（见 §2.3）
- **PanSou / torrent-search-mcp / TorAPI / DHTSearch**：均只有自托管，公共实例要么 200 恒空（PanSou）要么不存在；自建需要额外服务器与维护成本，不符合「本地工具加几个源」的目标

---

## 4. 为什么结果还是少：结构性原因（结合当前代码）

### 4.1 链路与上限总览

| 环节 | 代码位置 | 当前行为 | 对结果量的影响 |
|---|---|---|---|
| 显示上限 | `main_window.py:390` | `_result_limit = 200`（50–1999），`_render_merged()` 第 935 行 `view[:self._result_limit]` | **用户默认只看得到 200 条**，即使 `_merged` 里有更多；这是「一两百条」的第一直接原因 |
| 每源首轮上限 | 各适配器 | apibay 100、csv 25（`after` 游标一页）、animegarden 100（且无分页）、0cili 30 详情、heimabo 10 详情、nyaa/dmhy/bitsearch 等 100 | 首轮合并理论上限约 100+25+100+30+10+… ≈ 400，但下面几项会大幅削减 |
| 需代理源被排除 | `sources/__init__.py:45-49` | `select(ALL)` 过滤掉 `need_proxy=True` 且未配代理的源 | 本机代理未监听 → **6 个源（nyaa/dmhy/bitsearch/solid/knaben/yts）整体不参与**，其中 bitsearch 有 10 轮分页、yts 有 3 镜像，是分页能力的重灾区 |
| 自动补抓一轮 | `main_window.py:806-813` | 只对 `supports_more=True` 的源触发一次 `continue_search()` | 无代理下实际只有 csv(2 轮)/0cili(1 轮)/heimabo(9 轮) 参与；**csv 第二轮仅 15 条，第三轮到底** |
| 本地库合并 | `main_window.py:693-702` | `storage.search(q, limit=max(_result_limit,2000))` 后 `_add_merged` 按 infohash 去重 | 只合并**历史抓到并存库**的结果，不会凭空新增；搜新词时本地库为 0 |
| 熔断 | `main_window.py:758-775` | 网络失败或耗尽超时且 0 结果的源进 5 分钟冷却 | 偶发超时的源（animegarden 约 1/4 失败率）一旦命中冷却，后续搜索直接 0 贡献 |
| Ultra 模式 | `main_window.py:968-986` | 自动深翻分页源直到上限或饱和；默认上限仍是当前 `_result_limit` | 用户若没开 Ultra 并把 limit 调大，永远不会主动深挖 |

### 4.2 三个可能原因的判定

1. **是源不够吗？——部分是，但边际收益递减。** 直连能稳定出结果的源只有 apibay / 0cili / heimabo / csv / animegarden 五个；本轮新增 animegarden 分页 + animetosho + eztvx 后，直连源数到 7–8 个。但新源大多是**垂类**（动漫/剧集），对通用词增量有限。
2. **是每源上限太低吗？——是，而且这是当前最容易修的。** 最典型的是 AnimeGarden：API 明确返回 `pagination.complete=false`、支持 `pageSize=500`，但适配器写死 100 条且 `supports_more=False`。其次是 csv 一页 25 条、`more_rounds=2` 且第二轮只有 15 条。
3. **是关键词本身全网就这么多吗？——对中文词，往往是主因。** 实测 `三体`：apibay 100 条里 **0 条标题相关**（退化成最新种子列表，适配器会按 CJK 词元过滤掉），csv 25、animegarden 42、animetosho 18，三者近似 0 重叠 → 去重后约 80 条。`流浪地球`：csv 3、animegarden 3、animetosho 0。`ubuntu`：apibay 100 + csv 25 + animegarden 2 → 去重后约 113 条。**全网直连可触达的索引里就没有 1000 条这些词的结果**。

### 4.3 结论

用户看到「一两百条」是**四层叠加**：默认显示上限 200 → 6 个源被代理门槛排除 → 剩余源首轮/翻页上限都很小 → 关键词在直连索引里本身只有几十到一两百条。因此**单纯再加 2–3 个站不会让结果变成 1000+**，必须先解决显示上限和分页上限，再谈扩源。

---

## 5. 要搜出 1000+ 条，现实上需要什么

### 5.1 不配代理、只靠现有直连源（现实可达 ~300–500 条，1000+ 很难）

按实测上限估算（去重前）：apibay 100 + csv 25×3 页=75 + animegarden 500（若开分页）+ animetosho 75 + 0cili 30 + heimabo 100（10 页×10 详情）+ eztv 50×多页 + nyaa.net 75 ≈ **1100+ 条原始结果**；但：
- 中文词垂类源重叠少、总池子小（三体约 80 条），达不到 1000；
- 英文流行词（ubuntu / one piece）可达 1000+，但**必须**把 `_result_limit` 调到 1000+ 且开启 Ultra 深翻；
- 0cili/heimabo 的详情页抓取很慢（秒级/条），深翻 10 页墙钟时间会很长。

### 5.2 配代理（能多 5–6 个源，理论 +300–600 条）

代理解锁 `nyaa.si`（RSS 100/词）、`dmhy`（RSS 500/词，见适配器注释）、`bitsearch`（20/页 × 10 轮）、`solid`、`knaben`、`yts`（多清晰度/电影）。但**本机代理端口 7897 未监听**，必须先启动代理软件；`base._proxy_ok()` 会自动探活并降级直连，所以代理没开时不会全军覆没，但也拿不到这些源。

### 5.3 挂机积累 DHT 索引（个人机器不现实）

- Torrents-CSV 是**2021 年停更的静态数据集**（实测 `created_unix` 最新到 2026 年但 `scraped_date` 显示是再抓取的旧条目；分页到底仅 25×3 条），挂机不会让它增长。
- 自建 bitmagnet / DHTSearch 这类 DHT 爬虫：官方定位是「跑几周至几个月积累百万级 infohash」。个人家用机 + 无公网 IP / 无长期在线，**几周内很难超过现有 apibay 的 100 万条索引**；且 DHT 爬虫本身占用带宽和磁盘，与本项目「搜索工具」定位不符。
- 结论：**挂机不是短平快方案**，除非用户愿意部署一台长期在线服务器。

### 5.4 最实际的组合拳（按优先级）

1. 把 Ultra 面板的「数量上限」从默认 200 调到 1000–1999（代码已支持，用户只需在 Ultra 对话框设置）。
2. 给 AnimeGarden 开 `page/pageSize=500` 分页（§3.3）——单点收益最大。
3. 接入 AnimeTosho（§3.1）和 Eztvx.to（§3.2）。
4. 扩展 `NyaaSource` 加 `nyaa.net` 镜像（§3.4）。
5. 若用户确实需要中文词 1000+，需配代理解锁 dmhy/bitsearch/nyaa.si，或使用自建 DHT 索引——**但即使这样，`三体` 这种词仍然只有几十到一百多条真实资源**，不要承诺 1000+。

---

## 6. 已死 / 不划算的站（本轮新增，不建议接）

| 站 | 实测失败原因 |
|---|---|
| PanSou 公共实例 | 200 恒空（total=0），且是网盘/TG 资源，通常无 BT infohash |
| SubsPlease `f=search` | 200 + 0 字节 body |
| TheRARBG | 200 + 144KB，0 infohash |
| YourBittorrent API / YourBittorrent2 | 直连与 Chrome 指纹均超时 |
| Bangumi.moe / Libgen / Ext.to / TorrentFunk / MagnetDL / TorrentProject | 超时或 403 |
| TokyoTosho | DNS 失败 / 404 |
| 1337xx.to | TLS 握手超时 |
| 各种「公共 API 实例」 | torrent-search-mcp / TorAPI / DHTSearch 均为自托管，无可用公共服务 |
| 公开 Tracker HTTP scrape | 410 Gone；UDP scrape 仅可做热度，不能搜索 |
| Torrents-CSV 备用域 / AnimeGarden 镜像 / APIBay 镜像 | DNS 失败 / 404 / 超时，官方域仍唯一可用 |

---

## 资料来源（候选发现；可用性以本报告实测为准）

- [GitHub Search API：`torrent api created:>2025-01-01`](https://api.github.com/search/repositories?q=torrent+api+created:%3E2025-01-01&sort=stars&order=desc) — 发现 philogicae/torrent-search-mcp、Ryuk-me/Torrent-Api-py 等活跃项目
- [Ryuk-me/Torrent-Api-py 硬编码域名表](https://github.com/Ryuk-me/Torrent-Api-py/blob/main/torrent_api/_sites/urls.py) — 提取 AnimeTosho / SubsPlease / TokyoTosho / YourBittorrent / Eztvx.to 等端点
- [philogicae/torrent-search-mcp README](https://github.com/philogicae/torrent-search-mcp/blob/main/README.md) — 确认其 REST/MCP 服务为自托管、无公共实例
- [fish2018/pansou README](https://github.com/fish2018/pansou/blob/main/README.md) — PanSou API 参数 `kw` / `res`；公共实例 `pansou.app` 实测恒空
- [Lifailon/TorAPI](https://github.com/Lifailon/TorAPI) — 确认仅自托管，无公共搜索 API
- [BEP 15 UDP Tracker scrape](https://www.bittorrent.org/beps/bep_0015.html) — 协议依据；本机实测 `tracker.opentrackr.org:1337` 可用

> 合规声明：本报告仅评测公开检索接口的技术可用性与解析结构，检索关键词均为通用软件/影视名；不绕过付费墙/登录墙，不进行压力测试。资源合法性由使用者自行判断。
