# v2.0 搜索能力增强调研：更多搜索镜像站 / 更强搜索能力 / 更多结果

> 调研日期：2026-12-21。调研方式：**联网搜索候选（WebSearch + 抓取配置文档）＋ 在本机对 25+ 候选站逐一真实发 HTTP 请求**（Python 3.12 urllib / curl_cffi Chrome 指纹），解析响应中的 40 位 hex 与 32 位 base32 infohash。
>
> **本机网络环境（重要前提）**：本机代理 `http://127.0.0.1:7897` **未监听**（TCP connect_ex=10035 / WinError 10061），因此所有「代理」路径均如实记为「连接被拒绝」；下面的「实测可用」均指**直连**结果。这与 `HANDOFF.md` §18 记录的「7897 端口未监听」一致，也与 `RESEARCH_v2_search_quality.md` 的核心诊断一致：**未挂代理时真正通用的直连源只有 apibay/0cili/heimabo**。
>
> **证据分级**：本报告严格区分「✅ 实测拿到 infohash 结果」「❌ 实测失败（含具体原因）」「📖 仅网络资料提及、未验证」。**只有 ✅ 的站进入推荐接入清单**，📖 的站一律不推荐。
>
> 测试关键词统一用 `ubuntu` / `one piece`，辅以中文词 `流浪地球` / `三体` / `葬送的芙莉莲` / `天龙八部`，避免成人/敏感词；每站仅 1 次请求、串行/低并发、超时 8–20s，无压力测试、未触碰付费墙或登录墙。

---

## 0. 结论摘要（先看这里）

1. **找到 3 个直连可用、且现有 12 个源都覆盖不到的新源**，按优先级：
   - **Torrents-CSV**（`torrents-csv.com`，JSON API，通用 DHT 索引）——直连 0.6–2.9s，单关键词 25–40 条，中文命中好（`三体` 25 条），支持 `after` 游标深分页。与 apibay 是**独立索引**（ubuntu 仅 17% 重叠），能真正「增加结果」。**强烈建议优先接入**。
   - **AnimeGarden**（`api.animes.garden`，JSON API，中文动漫/字幕组聚合）——直连 3.9s，直接返回 magnet（base32 btih），中文命中极好（`葬送的芙莉莲` 100 条），与现有 Nyaa/DMHY 索引不同。建议作为中文动漫垂类源接入。
   - **EZTV**（`eztv.re`，JSON API，剧集专精）——**直连需 curl_cffi Chrome TLS 指纹**，urllib 超时但 curl_cffi 拿到 20 条 infohash；字段齐全、支持 `page=N` 翻页；但 `search` 参数无效，只能「最新剧集流 + 本地过滤」，对任意关键词召回有限。建议低优先级接入（或仅作影视垂类补充）。
2. **Nyaa 镜像 `nyaa.net`**（非现有 `nyaa.si`）直连偶发可用，`?page=rss` 拿到 75 条 infohash，但**不稳定**（同一脚本内 3 次里 2 次超时）。建议作为**已有 NyaaSource 的直连备选镜像**加入 `race_mirrors`，不单独推荐为新源。
3. **大量 2026 榜单/导航站推荐的站实测全部不可达**（1337x / TorrentGalaxy / BTDig / BT4G / Sukebei / YTS / SolidTorrents / btgoogle / LimeTorrents / Zooqle / RuTracker 等直连超时；代理路因端口未监听全部失败）。`btdb.to` / `btsow.com` / `btsow.icu` 则是**典型「HTTP 200 但恒空」**：返回 200 但页面是 bot 挑战或 JS 壳页，0 个真实 infohash。
4. **Knaben 的两个 API 域（api.knaben.org / api.knaben.eu）直连均超时**——网络资料说它「最稳、直连可达」，但本机不是，故按规则**不推荐**。现有 `KnabenSource` 用 `api.knaben.eu/api/v1/search`，本机同样超时，符合 `need_proxy=True` 的既有定位。
5. **耗时影响可控**：新增源都是单请求 JSON（0.6–4s），沿用 `race_mirrors` 并发首胜 + 单源 `search_budget`（默认 22s）+ 5 分钟熔断，对「全部源」搜索的墙钟时间几乎无影响（慢源被硬超时隔离，不等待）。

---

## 1. 候选发现与实测总表

字段说明：`直连` = 无代理；`代理` = `http://127.0.0.1:7897`（本机未监听）；`infohash` = 响应中解析到的 40 位 hex / 32 位 base32 数量（**已剔除全 0 哨兵与挑战 token 噪声**）。

| # | 站点 / 接口 | URL | 类型 | 直连实测 | 代理实测 | infohash | 证据 |
|---|---|---|---|---|---|---|---|
| 1 | 海盗湾 apibay | `https://apibay.org/q.php?q=ubuntu` | JSON | ✅ 200，0.55–13s（冷启动慢） | ❌ 10061 | 100 | ✅ |
| 2 | Torrents-CSV | `https://torrents-csv.com/service/search?q=ubuntu` | JSON | ✅ 200，0.6–2.9s | ❌ 10061 | 25–40 | ✅ |
| 3 | AnimeGarden | `https://api.animes.garden/resources?keyword=…` | JSON | ✅ 200，3.9s | ❌ 10061 | 55 hex + 45 base32 | ✅ |
| 4 | EZTV | `https://eztv.re/api/get-torrents?limit=20` | JSON | ⚠️ urllib 超时 / **curl_cffi Chrome 指纹 200，4–9s** | ❌ 10061 | 20 | ✅ |
| 5 | Nyaa 镜像 | `https://nyaa.net/?page=rss&q=…` | RSS | ⚠️ 偶发可用，8.5s（3 次中 1 次成功） | ❌ 10061 | 75 | ✅（不稳） |
| 6 | Knaben API (.org) | `https://api.knaben.org/v1` (POST) | JSON | ❌ 超时 | ❌ 10061 | 0 | ❌ |
| 7 | Knaben API (.eu) | `https://api.knaben.eu/api/v1/search` (POST) | JSON | ❌ 超时 | ❌ 10061 | 0 | ❌ |
| 8 | Bitsearch EU API | `https://bitsearch.eu/api/v1/search?q=ubuntu` | JSON | ❌ 超时 | ❌ 10061 | 0 | ❌ |
| 9 | Bitsearch TO API | `https://bitsearch.to/api/v1/search?q=ubuntu` | JSON | ❌ 超时 | ❌ 10061 | 0 | ❌ |
| 10 | BTGoogle | `https://btgoogle.com/partials/search/results?q=ubuntu` | HTML 片段 | ❌ 超时 | ❌ 10061 | 0 | ❌ |
| 11 | BTDig | `https://btdig.com/search?q=ubuntu` | HTML | ❌ 超时 | ❌ 10061 | 0 | ❌ |
| 12 | BT4G | `https://bt4g.org/search/ubuntu/1` | HTML | ❌ 超时（urllib 与 curl_cffi 均超时） | ❌ 10061 | 0 | ❌ |
| 13 | 1337x | `https://1337x.to/search/ubuntu/1/` | HTML | ❌ 超时（含 curl_cffi） | ❌ 10061 | 0 | ❌ |
| 14 | TorrentGalaxy | `https://torrentgalaxy.to/torrents.php?search=ubuntu` | HTML | ❌ 超时（含 curl_cffi） | ❌ 10061 | 0 | ❌ |
| 15 | Nyaa 官方 | `https://nyaa.si/?page=rss&q=…` | RSS | ❌ 超时（含 curl_cffi） | ❌ 10061 | 0 | ❌ |
| 16 | Sukebei | `https://sukebei.nyaa.si/`、`sukebei.nyaa.net` | RSS | ❌ 超时 | ❌ 10061 | 0 | ❌ |
| 17 | Sukebei CN | `https://sukebei.cn.nyaa.net/?page=rss&q=ubuntu` | RSS | ⚠️ 200 但 len=386、0 item、0 hash（空壳） | ❌ 10061 | 0 | ❌ |
| 18 | Mikan | `https://mikanani.me/RSS/Search?searchstr=ubuntu` | RSS | ❌ 超时 | ❌ 10061 | 0 | ❌ |
| 19 | DMHY | `https://share.dmhy.org/topics/rss/rss.xml?keyword=ubuntu` | RSS | ❌ 超时 | ❌ 10061 | 0 | ❌ |
| 20 | YTS | `https://yts.mx/api/v2/list_movies.json?query_term=ubuntu` | JSON | ❌ 超时（含 curl_cffi） | ❌ 10061 | 0 | ❌ |
| 21 | SolidTorrents | `https://solidtorrents.to/api/v1/search?q=ubuntu` | JSON | ❌ 超时（含 curl_cffi） | ❌ 10061 | 0 | ❌ |
| 22 | eztv.io | `https://eztv.io/api/get-torrents?limit=20` | JSON | ❌ 超时 | ❌ 10061 | 0 | ❌ |
| 23 | BTSOW | `https://btsow.com/search/ubuntu`、`btsow.icu` | HTML | ⚠️ 200 但是 JS 壳页（len 1.4–3KB，0 hash） | ❌ 10061 | 0 | ❌ |
| 24 | BTDB | `https://btdb.to/q/ubuntu` | HTML | ⚠️ 200，43KB urllib / 3.3KB curl_cffi，含 `botSignalToken`；唯一「hex」是挑战 token 非 infohash | ❌ 10061 | 0（真） | ❌ |
| 25 | CiliSoSuo | `https://www.cilisousuo.com/search?q=ubuntu` | HTML | ❌ WinError 10054 连接被重置 | ❌ 10061 | 0 | ❌ |
| 26 | AniBT | `https://anibt.net/api/seasons/anime` | JSON | ⚠️ 200 但无 infohash（番剧元数据，非种子） | ❌ 10061 | 0 | ❌ |
| 27 | UIndex | `https://uindex.org/search?q=ubuntu` | HTML | ❌ 403 Forbidden | ❌ 10061 | 0 | ❌ |
| 28 | TorrentSeeker | `https://torrentseeker.ch/search?q=ubuntu` | HTML | ❌ DNS 解析失败 | ❌ 10061 | 0 | ❌ |
| 29 | 磁力星球 | `https://so5.xingqiu.icu/s/ubuntu` | HTML | ❌ TLS internal error | ❌ 10061 | 0 | ❌ |
| 30 | CCMoka | `https://ccmoka.com/s/ubuntu` | HTML | ❌ 404 | ❌ 10061 | 0 | ❌ |
| 31 | LimeTorrents / Zooqle / Torlock / Kickass / ExtraTorrent / Torrentz2 / Glodls / YourBittorrent / TorrentDownloads / RuTracker | 各自搜索页 | HTML | ❌ 全部超时或 DNS 失败 | ❌ 10061 | 0 | ❌ |
| 32 | blutopia / beyond-hd（私密 Tracker） | 各自搜索页 | HTML | ⚠️ 200 但 bot 词/0 hash，且需注册登录 | ❌ 10061 | 0 | ❌（登录墙，不触碰） |

**「仅网络资料提及但未验证」的候选（📖，不推荐）**：Knaben「直连最稳」说法（实测本机超时）、`sukebei.cn.nyaa.net` 的 `/feed/magnet`、`/feed/torznab`、`/feed/eztv` 端点（首页 RSS 实测空壳，未逐一验）、Kiyoko 非官方 Sukebei API（`kiyoko-api.vercel.app` 超时）、TorrentsDigger/p2pget 等客户端里列举的 `1337x/btdig/bt4g/eztv/cilisousuo` 源（本机均不可用）。网络资料来源见文末「资料来源」。

---

## 2. 实测细节与「HTTP 200 但恒空」辨析

本项目反复踩过的坑是「站点返回 200，适配器解析出 0 条」，被误判为「用户关键词无结果」。本次实测明确区分：

- **真有结果**：响应里能直接解析出 ≥1 个 40 位 hex / 32 位 base32，且样例字段是标题/大小/做种（apibay、torrents-csv、animegarden、eztv、nyaa.net）。
- **200 但恒空**：
  - `btdb.to`：43KB HTML 里含 `"botSignalUrl"` / `"botSignalToken"` / `"botSignalTimestamp"`，是 bot 门禁页；curl_cffi 后页面缩到 3.3KB 仍 0 hash。唯一命中的「40 位 hex」是挑战 token，**不是 infohash**——若用朴素正则会被当成假种子入库。
  - `btsow.com` / `btsow.icu`：200，1.4–3KB 的 SPA 壳页，0 hash，与 `HANDOFF.md` §5 / `README.md`「BTSOW 搜索依赖 JS」完全一致。
  - `sukebei.cn.nyaa.net`：200 但 RSS 只有 386 字节、0 `<item>`。
  - `heimabo.top/search?q=ubuntu`：200 但 0 hash 属**正常**——该站哈希在详情页，现有 `HeimaSource` 走「列表→详情页」两段式并逆向左 JS 挑战，直接对搜索页正则当然拿不到；不作为死站。
- **超时/被墙**：绝大多数海外站走本机直连 8–15s 超时；代理路全部 WinError 10061。这与 `RESEARCH_v2_search_quality.md` 的 1.1 节结论吻合——**不是适配器写得少，是网络到不了**。

**中文命中验证（关键）**：

| 源 | ubuntu | one piece | 流浪地球 | 三体 | 葬送的芙莉莲 | 天龙八部 |
|---|---|---|---|---|---|---|
| apibay | 100 | （超时未取） | — | — | — | — |
| torrents-csv | 25（+15 翻页） | 25（+25 翻页） | **3** | **25** | — | **1** |
| animegarden | 2 | 45 | **3** | — | **100** | — |
| nyaa.net | 超时 | 75 | 超时 | — | — | — |

（「—」= 未测，非 0。）

---

## 3. 推荐接入清单（仅列实测拿到结果的站）

### 3.1 排序与总览

按「结果量 / 稳定性 / 接入成本 / 是否需代理 / 中文命中」综合排序：

| 优先级 | 源 | adapter id / 类名 | 类型 | 直连 | infohash 来源 | 复杂度 | 代理/指纹 | 与现有源重叠 |
|---|---|---|---|---|---|---|---|---|
| P0 | Torrents-CSV | `csv` / `TorrentsCsvSource` | JSON API | ✅ 稳定 0.6–2.9s | `torrents[].infohash`（40 hex，直出） | **小** | 无需代理；普通 urllib 即可 | 与 apibay 独立 DHT：ubuntu 17% 重叠、one piece 0%；**新增结果多** |
| P1 | AnimeGarden | `animegarden` / `AnimeGardenSource` | JSON API | ✅ 3.9s（偶发超时） | `resources[].magnet` 里的 base32 btih，需转 40 hex | **小–中** | 无需代理；建议 `race_mirrors`/重试兜底 | 中文动漫垂类；与现有 Nyaa/DMHY 内容同源但索引不同，one piece 与 csv 0 重叠 |
| P2 | EZTV | `eztv` / `EztvSource` | JSON API | ⚠️ 仅 curl_cffi | `torrents[].hash`（40 hex，直出） | **中** | **需 curl_cffi Chrome 指纹**（urllib 超时）；`search` 参数无效，须本地过滤 | 剧集垂类，与 YTS（电影）互补；与通用源部分重叠 |
| P3（镜像扩展） | Nyaa 直连镜像 | 扩展 `NyaaSource.domains`，或新 `nyaa_direct` | RSS | ⚠️ 偶发 8.5s | `<nyaa:infoHash>` | **小** | 无需代理但不稳定 | 与现有 Nyaa（nyaa.si，需代理）内容近似——目标是**给无代理用户补动漫结果**，不是新增索引 |

> 说明：`apibay` 已接入且直连可用，本报告不重复推荐；它只是本次重叠度分析的对照基准。

### 3.2 为什么这 4 个值得接（数据支撑）

- **Torrents-CSV**：`ubuntu` 两页共 40 条，其中 23 条是 apibay 没有的；并集从 100→124。中文词 `三体` 25 条、样本名 `三体-Three-Body (2023) S01E01`，说明索引含中文影视。字段最全（seeders/leechers/completed/scraped_date），几乎照抄 `solid.py` 的 `parse_rows` 即可。
- **AnimeGarden**：`葬送的芙莉莲` 100 条，样本是「喵萌奶茶屋…BDRip…简日双语」，直接给 base32 magnet；`provider` 字段标明来源（dmhy/bangumi.moe），等于把现有 DMHY 的 RSS 能力以**结构化 API + 直连**方式补回来。
- **EZTV**：`eztv.re` 直连 + Chrome 指纹可拿 20 条/页、`page=2` 有全新剧集、`torrents_count` 显示索引 111 万+ 条。适合「影视垂类补充」，但关键词搜索无效是硬限制。
- **Nyaa 镜像**：`nyaa.net` 的 RSS 与 `nyaa.si` 同构（`<nyaa:infoHash>`），可直接复用现有解析器，唯一价值是**无代理环境下动漫源不再 0 贡献**。

---

## 4. 已死 / 不划算的站（不建议接）

| 站 | 实测失败原因 | 结论 |
|---|---|---|
| Knaben (.org/.eu) | 直连超时；代理端口未监听。网络资料称「最稳」但本机不成立 | 不新增镜像；保持现有 `need_proxy=True` 定位 |
| Bitsearch (EU/TO API + 主站) | 全域名直连超时，curl_cffi 也超时 | 现有源已 `need_proxy=True`，不加新域 |
| 1337x / TorrentGalaxy / BTDig / BT4G / btgoogle | 直连+Chrome 指纹均超时 | 榜单常客但本机不可达，不接 |
| Nyaa.si / Sukebei / Mikan / DMHY / YTS / SolidTorrents | 直连超时（现有源已标 `need_proxy=True`）；curl_cffi 无改善 | 保留现有适配器，仅 Nyaa 加直连镜像 |
| BTSOW (.com/.icu) | 200 但 JS 壳页、0 hash（与 README 记录一致） | 已默认关闭，保持 |
| BTDB | bot 挑战页，`botSignalToken` 是假 hash 噪声 | 不接；即便引入正则也会污染入库 |
| CiliSoSuo | WinError 10054 连接重置 | 不接 |
| uindex | 403 | 不接 |
| AniBT | 200 但只有番剧元数据，无种子/infohash | 不做搜索源 |
| 磁力星球 / CCMoka / torrentseeker | TLS error / 404 / DNS 失败 | 导航站信息过时，不接 |
| LimeTorrents / Zooqle / Torlock / Kickass / ExtraTorrent / Torrentz2 / Glodls / YourBittorrent / TorrentDownloads / RuTracker | 超时或 DNS 失败 | 不接 |
| blutopia / beyond-hd | 私密 Tracker，需注册登录（bot 词/0 hash） | **登录墙，按执行要求不触碰、不接** |

---

## 5. 接入方案（细到可直接写 adapter）

以下均假设放在 `magent/sources/`，继承 `SearchSource`，复用 `base.py` 的 `SearchResult`、`parse_size`、`extract_infohash` / `to_int` / `race_mirrors`。

### 5.1 `TorrentsCsvSource`（P0，小）

- **URL 模板**：`https://torrents-csv.com/service/search?q={urlencode(q)}`；翻页追加 `&after={next}`（`next` 是整数游标，实测 855893 → 1161769；`page=`/`offset=` **无效**，勿用）。
- **响应结构**（实测）：
  ```json
  {"torrents": [{"infohash": "232cd67e…", "name": "Ubuntu Linux Bible …",
                 "size_bytes": 8554738, "created_unix": 1784214068,
                 "seeders": 23, "leechers": 0, "completed": 100,
                 "scraped_date": 1796001035, "id": 2249}],
   "next": 855893}
  ```
  无结果时 `{"torrents": [], "next": null}`（真实 0 结果，不是故障）。
- **字段映射**：`infohash` → `SearchResult.infohash`（40 hex，直接小写）；`name` → `name`；`size_bytes` → `total_size`（int）；`seeders` → `seeders`；`created_unix` → `added`（已是 Unix 秒）。`scraped_date` 是抓取时间，仅可选展示，不要当 added。
- **infohash 正则**：无需正则，字段直出；防御性校验 `len(ih)==40 and re.fullmatch(r'[0-9a-fA-F]{40}', ih)`，并排除全 0 哨兵。
- **分页**：`supports_more=True, initial_pages=1, more_rounds=2`（实测两页共 40 条，第 3 页返回 0 条到底）。`search_more(query, page)` 用 `after` 游标，**注意基类 `page` 是数字而非游标**——建议 adapter 内部用一个实例字典缓存 `{query: next_cursor}`，或用 `page` 递增时顺序回放 `after`：更稳妥的写法是把 `search_more` 自己发 `q` + `after=<上次保存的 next>`，并在一次搜索会话内维护游标。
- **类属性建议**：`id="csv"`, `name="Torrents-CSV (DHT)"`, `need_proxy=False`, `probe_url="https://torrents-csv.com/service/search?q=test"`, `probe_marker='"torrents"'`, `site_url="https://torrents-csv.com"`, `search_budget=0`（默认 22s 足够，实测 <3s）。
- **复杂度**：小，约 50–60 行，基本是 `solid.py` 的字段改名版。
- **注意**：首页 `https://torrents-csv.com/` 是 Anubis 类「Making sure you're not a bot」挑战页（0 hash），但 `/service/search` API **无需挑战、直连可用**——`site_url` 可指向首页供浏览器打开，健康检查务必探 API 而非首页。

### 5.2 `AnimeGardenSource`（P1，小–中）

- **URL 模板**：`https://api.animes.garden/resources?keyword={urlencode(q)}`。
- **响应结构**（实测）：
  ```json
  {"status": "ok",
   "resources": [{"id": 706362, "provider": "dmhy",
     "title": "[DBD-Raws][4K_HDR][流浪地球2…][2160P]…",
     "href": "https://share.dmhy.org/topics/view/…",
     "type": "合集",
     "magnet": "magnet:?xt=urn:btih:HAPCP7A3K4IAUG3VXLUHIWEWZOSSEASL",
     "size": 18790481920, "createdAt": "2024-11-17T16:14:00.000Z",
     "fetchedAt": "…", "publisher": {…}, "fansub": {…}}],
   "pagination": {…}, "filter": {…}}
  ```
- **字段映射**：`title` → `name`；`size`（字节 int）→ `total_size`；`createdAt`（ISO8601）→ `added`（用 `datetime.fromisoformat(...replace("Z","+00:00"))` 再 `.timestamp()`）；`provider` 可放入 `SearchResult` 的 extra 字段（如 `via`）。
- **infohash 正则**：`re.search(r"magnet:\?xt=urn:btih:([A-Z2-7]{32,60}|[0-9a-fA-F]{40})", magnet)`，取捕获组交给现有 `magnet.parse(f"magnet:?xt=urn:btih:{cap}")["infohash"]` 归一化为 40 位 hex（**与 `zero_cili.py` 的 `extract_infohash_from_detail` 完全同构**）。base32 必须归一化，否则与 hex 源去重失效（HANDOFF §10 bug 已记录此坑）。
- **分页**：响应含 `pagination`，本次未深挖其参数；首轮取 `resources` 即可，`supports_more=False` 起步（避免引入未验证参数）。
- **类属性建议**：`id="animegarden"`, `name="AnimeGarden (中文动漫)"`, `need_proxy=False`, `probe_url="https://api.animes.garden/resources?keyword=test"`, `probe_marker='"resources"'`, `search_budget=20`（实测 3.9s，偶发超时给一次重试余量）。
- **复杂度**：小–中（约 60–70 行，ISO 时间 + base32 归一化是主要增量）。建议套一层 `race_mirrors` 或基类自带的两次重试应对偶发超时。

### 5.3 `EztvSource`（P2，中）

- **URL 模板**：`https://eztv.re/api/get-torrents?limit=100&page={N}`（`page` 实测有效：`page=2` 返回不同剧集）。
- **请求方式**：**必须用 curl_cffi**：`curl_cffi.requests.get(url, impersonate="chrome", timeout=12)`；urllib 直连必超时。项目已装 curl_cffi 0.16.3（`HANDOFF.md` §2），`javdb.py` 已有 urllib→curl_cffi 回退范式，照抄即可。适配器内用 `try: from curl_cffi import requests as cffi ... except ImportError: 返回 []`（保持可选依赖语义，与 `headless.py` 一致）。
- **响应结构**（实测）：
  ```json
  {"torrents_count": 1114267, "limit": 20, "page": 1,
   "torrents": [{"id": 3207680, "hash": "1335537a3646a3aba18653bf98674b38546d175f",
     "filename": "Universal.Basic.Guys.S03E12.720p…mkv",
     "magnet_url": "magnet:?xt=urn:btih:…",
     "title": "Universal Basic Guys S03E12 720p HEVC x265-MeGusta EZTV",
     "imdb_id": "23469464", "season": "3", "episode": "12",
     "seeds": 0, "peers": 0, "date_released_unix": 1797841572,
     "size_bytes": "158140295"}]}
  ```
- **字段映射**：`hash` → infohash（40 hex 直出）；`title`（或 `filename`）→ name；`size_bytes` 是**字符串数字**，用 `to_int`；`seeds` → seeders；`date_released_unix` → added。
- **关键词过滤**：`search` / `imdb_id` 参数实测**超时或无效**（`imdb_id` 返回的仍是最新列表）——因此 `search(query)` 应抓最新 100 条后在本地用不区分大小写的标题子串过滤（可借用 `apibay._relevant` 的拉丁词元思路）。**这意味着冷门/老剧集搜不到**，报告需如实标注此限制。
- **类属性建议**：`id="eztv"`, `name="EZTV (剧集)"`, `need_proxy=False`, `probe_url="https://eztv.re/api/get-torrents?limit=1"`, `probe_marker='"torrents"'`, `search_budget=20`（实测 4–9s）。
- **复杂度**：中（curl_cffi 依赖 + 本地过滤 + 可选分页），约 70–90 行。

### 5.4 Nyaa 直连镜像（P3，扩展现有源，小）

- 在 `nyaa.py` 增加 `MIRRORS = ("https://nyaa.si", "https://nyaa.net")`，把现有单次 `_http_get` 改为 `race_mirrors(MIRRORS, fetch, timeout)`（`nyaa.si` 需代理时快速超时，`nyaa.net` 直连偶发胜出；两者 RSS 同构，`<nyaa:infoHash>` / `<nyaa:size>` / `<nyaa:seeders>` / `<pubDate>` 字段一致）。
- 注意 `nyaa.net` 实测 3 次中 2 次握手超时，**不能把 `need_proxy` 改成 False 后独占**——应保持双镜像竞速，让它成为无代理时的「尽力而为」补充。复杂度小（约 10 行改动）。

### 5.5 对「全部源」搜索耗时的影响评估

- 新增 JSON 源都是单请求：csv 0.6–2.9s、animegarden 3.9s、eztv 4–9s（curl_cffi）。以 `main_window._web_search` 的并发模型，各源在独立线程里跑，墙钟时间取**最慢的源**而非求和。
- `base.race_mirrors` 并发首胜：Nyaa 双镜像同时发，快的那个赢，慢的不等待（`ex.shutdown(wait=False)`）。
- 单源硬超时 `_budget_for`：默认 `web_timeout(12)+10=22s`；给 animegarden/eztv 显式 `search_budget=20`，超时即熔断 5 分钟，不会每轮拖慢。
- 结论：接入 3–4 个新源对现有「全部源」一轮搜索（历史实测 24.2s，被墙源自动熔断）的**额外耗时预计 <5s**，且无代理环境下 animegarden/csv 都能出结果，净收益为正。
- 注册方式：在 `magent/sources/__init__.py` 的 `SOURCES` 追加新实例；`web_sources` 配置开关与下拉框会按 `id` 自动生成（README「新增一个源」说明），**UI 无需改动**；建议在 `magent/health.py` 的 `SEARCH_URLS`/`BROWSER_SITES` 同步补站点跳转模板。

---

## 6. 建议的实施顺序

1. 先接 **Torrents-CSV**（P0）——单文件、纯标准库、收益最大，配 2–3 个离线解析单测（fixture 用本报告实测 JSON 片段）。
2. 再接 **AnimeGarden**（P1）——补中文动漫与 base32 归一化，与现有 DMHY 形成直连备份。
3. 视用户对剧集的需求决定是否接 **EZTV**（P2）——引入 curl_cffi 路径，但受限于「只能最新流」。
4. 最后把 `nyaa.net` 作为镜像塞进现有 NyaaSource（P3），零新增源即可改善无代理动漫结果。
5. 同步更新 `README.md` 的源表与「直连实测」说明、`HANDOFF.md` 的站点情报。

---

## 资料来源（网络检索，仅供候选发现；可用性以本报告实测为准）

- [magnet-cli 示例配置（cargo/docs.rs）：提取 api.knaben.org / bitsearch.eu / btgoogle / animegarden / mikan / sukebei 等端点](https://docs.rs/crate/magnet-cli/latest/source/config.example.toml)
- [magnetsearch SEARCH-BACKEND.md（GitHub）：knaben/cilisousuo/btdig/bt4g/eztv/bangumi 接口与字段](https://github.com/shiquan0505/magnetsearch/blob/main/docs/SEARCH-BACKEND.md)
- [Torrents.csv 服务端仓库（Codeberg）：`service/search?q=&after=` 官方 API 说明](https://codeberg.org/heretic/torrents-csv-server)
- [Sukebei RSS 文档：Nyaa 系 `?page=rss` 与 feed 端点](https://sukebei.cn.nyaa.net/rss)
- [AnimeGarden 项目页（topopensource.ai）：中文动漫 REST/RSS API](https://topopensource.ai/projects/yjl9903-animegarden)
- [AniBT Wiki：公开 read API/RSS](https://wiki.anibt.net/zh-Hant)
- [TechPP 2026 最佳 torrent 搜索引擎榜单（候选发现，未逐一验证）](https://techpp.com/2023/06/02/best-torrent-search-engines/)
- [2026 磁力站中文榜单/导航（候选发现，多数实测失效）](https://bpgdh.com/17887.html)

> 合规声明：本报告仅评测公开检索接口的技术可用性与解析结构，检索关键词均为通用软件/影视名；不绕过付费墙/登录墙，不进行压力测试。资源合法性由使用者自行判断。
