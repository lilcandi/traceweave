# 蛛丝马迹 · TraceWeave

> **沿蛛丝马迹，织出互联网全貌。 / Weave the web. Trace every clue.**
>
> 蛛丝马迹是一款面向互联网信息挖掘的开源桌面工具。它像一张会思考的蜘蛛网，
> 从网页、站点、索引与公开数据源中沿线索追踪、横向扩展、交叉验证，把分散的
> 页面、文件、链接与磁力信息串成可检索的知识脉络。
>
> v3.0 起在原有磁力搜索与下载能力之上，向「广泛、深度、多维度」的信息检索平台演进。
> 所有数据存储于本地 SQLite，无遥测、无账号。

## 功能

- **DHT 混合爬取**：被动嗅探网络中的 get_peers/announce_peer 流量 + 主动路由表广度爬取，默认限速 150 包/秒
- **元数据自动抓取**：通过 BEP-9 ut_metadata 向 peer 获取真实文件名与文件清单（`upload_mode`，只取元数据不取内容，用于搜索结果展示）
- **内置下载器（磁力/BT，2026-12 新增）**：搜索结果新增「用内置下载器下载」，基于 libtorrent 真实下载到本地目录，支持暂停/继续/删除、并发数与保存目录可在设置里配置，与「用下载工具打开」（交给系统默认 BT 客户端）并存，两者自行选择
- **本地全文搜索**：SQLite FTS5（trigram 分词），支持中文子串、类型过滤（视频/音频/文档/软件/压缩包）、大小过滤与多维排序
- **结果管理**：收藏、搜索历史、一键复制磁力链接、导出 CSV/JSON、批量导入磁力文件
- **eD2K 网络搜索**：直连 eDonkey 服务器网络检索 ed2k:// 链接（无需代理），支持大小范围过滤与数量选择；可一键复制到 eMule/迅雷/115，或直接「用 eMule/aMule 打开」转交本机已安装的客户端下载（未安装时给出提示，本软件不自研 ed2k 文件传输协议）
- **桌面 UI**（PySide6）与 CLI 双入口

## 易用性（2026-12 新增）

- **结果内筛选**：表格上方筛选框，空格=全部包含，`-词`=排除（如 `1080p 中字 -cam`），Esc 清空
- **合并同名资源**：勾选后同片不同版本只显示做种最多的一条，标注 `[+N 版本]`
- **用下载工具打开**：交给系统默认 BT 客户端（Enter / 右键 / 预览区按钮），同时复制
- **收藏夹**：源下拉框「⭐ 收藏夹」；★ 标记；Ctrl+D 收藏/取消
- **热度排序**、**文件列表预览**（DHT 抓过元数据的条目）
- **记住界面状态**：窗口大小、列宽、源/类型/排序、合并开关
- **快捷键**：Ctrl+F 搜索框 · Ctrl+L 筛选 · Ctrl+C 复制 · Ctrl+E 导出 · Ctrl+D 收藏 · Enter 下载
- 低频工具（JavDB/eD2K/字幕/导入/导出）收进「🧰 工具」菜单；导入支持 GBK
- bitsearch/solid/yts **镜像并发竞速**，被墙镜像不再串行白等

## 快速开始

依赖：Windows 10/11，Python 3.10–3.12（libtorrent wheel 覆盖范围）。

```powershell
# 1. 安装依赖（本机已装 Python 3.12 于 %LOCALAPPDATA%\Programs\Python\Python312）
python -m pip install -r requirements.txt

# 2. 启动桌面界面
python -m magent.ui

# 3. 或使用 CLI：后台爬 1 小时
python -m magent crawl --duration 3600

# 4. 搜索本地索引
python -m magent search "星际穿越" --type video
python -m magent search "" --order size --limit 20

# 5. 批量导入磁力链接（文本文件每行一条）
python -m magent import magnets.txt

# 6. 导出
python -m magent export --out results.csv --query "ubuntu" --format csv
```

界面使用：点「启动爬虫」→ 等待状态栏出现"已发现 N / 元数据成功 M"→ 在搜索框查询。

## 项目结构

```
magent/
├── bencode.py      # Bencode 编解码（BEP-3，自研零依赖）
├── magnet.py       # Magnet URI 解析/构造
├── krpc.py         # KRPC 消息与 compact 节点编解码（BEP-5）
├── dht/spider.py   # DHT 混合爬虫（asyncio UDP）
├── metadata.py     # libtorrent 元数据抓取线程
├── storage.py      # SQLite/FTS5 存储层（DB 即任务队列）
├── pipeline.py     # 线程编排与统计写盘
├── cli.py          # 命令行入口
└── ui/             # PySide6 桌面界面
tests/              # pytest 单元测试
data/               # 运行时生成：magnet.db / config.json / stats.json
```

## 配置项（data/config.json）

| 键 | 默认 | 说明 |
|---|---|---|
| dht_port | 0 | DHT 监听端口，0=随机 |
| out_pps | 150 | 主动爬取发包速率上限（0–2000） |
| routing_limit | 4096 | 路由表容量 |
| meta_concurrency | 24 | 元数据并发抓取数 |
| meta_timeout | 90 | 单个元数据超时（秒） |
| meta_attempts | 2 | 失败重试上限 |
| id_rotate_sec | 240 | DHT node ID 轮换周期（秒），0=关闭。轮换可采样不同键空间区域，提升嗅探覆盖面 |

## 常见问题

- **元数据一直抓不到？** 冷门 infohash 可能无活跃 peer。失败 2 次后自动放弃；可调高 `meta_concurrency`。未安装 libtorrent 时自动进入"仅嗅探"模式（只存 infohash 和 dn）。
- **搜索没有中文结果？** 索引需先跑一段时间积累数据；中文依赖 trigram 分词（SQLite ≥3.34，标准安装均满足）。
- **想更快/更省流量？** 调整 `out_pps`；设为 0 即纯被动嗅探。

## 搜索源（多站聚合）

右上角下拉框选择搜索范围：**🌐 全部源**（并发聚合）/ **💻 本地索引**（DHT 爬虫积累的本地库）/ 单个指定源。结果按 infohash 去重合并，网络源结果自动入库（有名称即跳过元数据抓取，避免刷爆队列），后续在本地源也能复搜到。

内置源（`magent/sources/`，均为"只读搜索"适配器）：

| 源 | 类型 | 说明 |
|---|---|---|
| 海盗湾 (apibay) | JSON API | 稳定可用；无匹配时会退化返回最新列表，适配器已做相关性过滤；中文片名经翻译桥转英文检索 |
| 无极磁链 (0cili) | 服务端表格渲染 | **中文内容命中好**；0cili.org/0cili.com/cili.uk/wuji.me 四镜像轮换，两段式（列表→并发抓详情页取磁力） |
| 黑马磁力 (heimabo) | 服务端表格渲染 | **磁力库很齐全**，直连可用；自建 JS 挑战已逆向破解（纯 HTTP 通关，无需浏览器）；两段式（列表→串行抓详情页取哈希，同会话限流严格） |
| Nyaa (动漫) | RSS | `<nyaa:infoHash>` 直出 infohash，无需抓详情；日系/动漫索引强 |
| 動漫花園 (dmhy) | RSS | 中文动漫 BT 站，中文关键词直出，单次 500 条；infohash 为 base32，已归一化去重 |
| Bitsearch | HTML | DHT 聚合索引，通用资源兜底；支持真实分页（`&page=N`），是「继续搜索」的主力 |
| Solid Torrents | JSON API | 独立索引站；`.to`/`.net` 双镜像轮换 |
| Knaben | JSON API（POST） | 元搜索聚合站，覆盖面广；API 在 api.knaben.eu |
| YTS 电影 | JSON API | 电影资源专精，做种数普遍高；多镜像轮换；中文查询自动转英文译名（与海盗湾同一翻译桥） |
| Torrents-CSV (DHT) | JSON API | 独立 DHT 索引，直连可用；单关键词 25–40 条，中文命中好；支持 `after` 游标深分页；与 apibay 结果重叠低，是「更多结果」的主力 |
| AnimeGarden (中文动漫) | JSON API | 中文动漫/字幕组聚合，直连可用；直出 base32 magnet（已归一化去重）；中文关键词命中极好；偶发超时已加重试兜底 |

> **直连实测（2026-12）**：apibay / 0cili / heimabo / Torrents-CSV / AnimeGarden 不挂代理即可用；nyaa / dmhy / bitsearch / solid / knaben / yts 在本机需代理。连通性随网络环境变化，以底部「源状态」栏的实时检测为准。

> **默认关闭的源**：BTSOW（站点长期无结果）、磁力蜘蛛 btmovi、黑马磁力镜像 heimacili（均被 Cloudflare/403 拦住）。它们仍保留在设置与源状态栏里，站点恢复后勾选即可启用——默认关闭是为了避免每次「全部源」搜索都白等一个完整超时。

> **单源硬超时**：每个源的实际等待上限默认为 `web_timeout + 10s`（22s）；两段式抓详情的慢源单独放宽（黑马磁力 45s、无极磁链 35s，由适配器的 `search_budget` 声明）。被黑洞的站点/多镜像轮换不会再无限拖住整轮搜索，超时源自动冷却 5 分钟。

> **失败熔断**：某个源连续失败、或耗尽整个超时预算仍 0 结果（多半是死站/被墙），会自动冷却 5 分钟不再参与搜索——死站不再拖慢每次查询，恢复后自动重新加入。

> **死代理自动降级**：设置里配置了代理但代理软件没开（如 Clash 已退出）时，全局搜索会自动降级为直连——直连可达的源照常出结果，而不是所有源集体失败；代理重新上线后自动切回。健康检查里的"代理探测"不受影响（如实反映代理状态）。

> **已下架**：老王磁力、SkrBT（Cloudflare turnstile 盾 + WAF，适配器类已删除，仅保留域名监控与浏览器直达入口，复活需重新实现）、BTSOW（搜索依赖 JS 且接口对无头客户端有指纹要求，适配器代码保留在 `btsow.py`，站点恢复时重新注册即可）。
> 已收录黑马磁力（heimabo.top，其自建「recaptcha v4」JS 挑战已按协议自动化通关）；磁力猫/磁力狗域名已失效。
> 连通性会随网络环境变化——用「源健康检查」页面随时确认（含候选站点监控）。

**继续搜索**：点底部「继续搜索」按钮，支持翻页的源（Bitsearch 深翻、黑马磁力 10 页、无极磁链换英文译名）会接着抓增量，结果按 infohash 去重合并入库；Ultra 饱和搜索会自动连续翻页，直到达到数量上限或全域饱和。

**中文查询增强**：无极磁链支持翻页抓满候选（每页 15 条）；海盗湾针对中文片名会**并行检索中文原词与英文译名**两条查询再合并去重（译名走 MyMemory 免费翻译桥，缓存于 `data/zh2en.json`），中文标题与英文标题资源都不漏。

**网络代理**：设置 → 「网络代理」填入本地代理端口（如 Clash 的 `http://127.0.0.1:7890`），所有网络源请求与无头浏览器都会走该代理——被墙的源站（老王磁力/SkrBT/BTSOW/JavDB 等）在挂代理后即可直达。

## eD2K 网络搜索（独立窗口）

底部栏「🔗 eD2K」按钮 → 独立窗口，直连 **eDonkey 服务器网络**检索 ed2k:// 链接：

- 协议级实现（登录 → 搜索树 → 多服务器并发聚合 → hash 去重按可用源排序），无任何第三方 API
- 服务器列表取自 emule-security.org 维护的官方 server.met（缓存 1 小时），结果多服务器去重合并
- **大小范围过滤**（如 ≥1GB 且 ≤4GB）直接下推给服务器筛选（协议数值节点），客户端双重校验；**结果数量**可选 100/300/500/1000
- 选中结果 → 面板显示完整 ed2k 链接 → 一键复制（eMule / 迅雷 / 115 网盘均可直接使用）
- 大结果包 zlib 压缩自动解压；单服务器失联自动跳过，不影响整体
- 说明：ed2k 资源没有 BT infohash，不进本地磁力索引管线，结果即搜即用；eD2K 网络的中文资源量已远少于鼎盛时期（网页版 ed2k 搜索引擎已全灭，协议直连是仅存的可自动化途径）

## JavDB 番号搜索（独立窗口）

底部栏「JavDB」按钮 → 独立窗口：
- 输入番号/关键词搜索 → 左侧结果列表（封面缩略图 + 番号 + 标题）
- 点选任意结果 → 右侧详情面板：元信息 + **磁力列表**（名称/大小/日期/高清·字幕标签），每条一键复制完整磁力链接
- 全部请求走设置里的网络代理（javdb.com 被墙，Clash/V2Ray 均可）；适配器见 `magent/javdb.py`

## 界面主题

**黑白双主题**：深色「黑丝」（近黑底白缎）/ 浅色「白丝」（白底黑缎），底部栏「🌙 深色 / ☀️ 浅色」按钮**一键即时切换**，无需重启；默认深色，设置里也可改。QSS 见 `magent/theme.py`。

## 在浏览器打开源网站

底部常驻的「源状态 ♡」栏列出全部内置源与三态色点：**绿=直连可用、黄=需代理、红=不通**。

- **左键点色点**：在系统浏览器打开该站；搜索框有关键词时直接打开该站的搜索结果页
- **右键菜单**：打开全部「直连可用」的站点，或进入详细检测对话框（含候选站点监控）
- **「重试」**：重新并发检测所有源

应用内被 WAF/JS 门禁拦住的站点，用真实浏览器打开即可正常搜索。站点清单与搜索路由模板见 `magent/health.py` 的 `SEARCH_URLS` / `BROWSER_SITES`。

## 缩略图预览

- 界面右侧为**预览面板**：点选任意结果行 → 显示预览图 + 名称/大小/来源/做种数 + 一键复制磁力
- 图源链 `magent/thumbs.py`（按精度排序）：
  1. **whatslink.info** —— magnet.pics（磁力印象）背后的公开 API，**按 infohash 精准返回视频截图**（即"磁力印象方案"，无需 API Key）
  2. **TVMaze** —— 按标题返回剧集海报
- 图片缓存于 `data/thumbs/`（打包版 `%LOCALAPPDATA%\magent\thumbs`）；whatslink 未索引的资源回退占位卡
- 扩展图源：往 `HASH_PROVIDERS` / `PROVIDERS` 列表追加函数即可

## 无头浏览器模式（设置→无头浏览器）

- 勾选后，BTSOW 等 **JS 挑战型源站**改用 Playwright（Chromium 无头）真实渲染页面再解析
- 懒加载设计：不开开关零开销；首次开启若缺内核，后台自动执行 `playwright install chromium`
- **打包版 v2.0 起改为可选组件包**（瘦身约 100MB）：主程序不再内置 playwright；需要
  JavDB 登录/无头浏览器模式的用户，另外下载 `MagnetSearch-headless-addon.zip`
  （见 `build_headless_addon.py`），解压出的 `headless_addon` 文件夹放到
  `MagnetSearch.exe` 同级目录即可，程序会自动识别；内核仍存于
  `%LOCALAPPDATA%\ms-playwright`，缺失时用 `MagnetSearch.exe --install-browser` 补装
- 现实预期：对纯 JS 门禁站点有效；对 Cloudflare turnstile 盾（如老王磁力当前状态）无头 Chromium 仍可能被拦，属业界共同难题
- 源码模式需先安装：`pip install playwright && playwright install chromium`

## 源健康检查

- 主界面底部的「源状态 ♡」栏（或 CLI `MagnetSearch-cli.exe health`）并发探测：
  - **内置源**：✅ 直连可用 / ⚠ 需代理 / ❌ 不通，附延迟
  - **候选站点监控**：黑马磁力、磁力蜘蛛、BTSOW.icu 等非内置站存活状态（域名轮换频繁，此页可一眼看出谁换了域名）
- 扩展海报源：往 `PROVIDERS` 列表追加函数即可（如 Bangumi/TMDB，网络可达时自动生效）

**新增一个源**：在 `magent/sources/` 继承 `SearchSource`，实现 `search(query) -> list[SearchResult]`（约 40 行），在 `__init__.py` 的 `SOURCES` 注册即可，UI 下拉框与设置开关自动出现。

**搜索源启停**：设置对话框按源勾选，写入 `web_sources` 配置。

## 打包为 exe（M3）

项目已支持 PyInstaller 打包（产物在 `dist/`，数据目录自动切换到 `%LOCALAPPDATA%\magent`）。**请直接从仓库里的 spec 文件构建**——两个 spec 都 `excludes=['playwright']`（均有测试锁定；v2.0 起 UI 也不再内置）：

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean MagnetSearch.spec
python -m PyInstaller --noconfirm --clean MagnetSearch-cli.spec
python build_headless_addon.py   # 可选：需要 JavDB 登录/无头浏览器模式才用得到
```

> 若用命令行参数重新生成 spec，会覆盖掉 excludes 配置（playwright 又被打进去，白胖约 100MB）——生成后需手工补回 `--exclude-module playwright`，或直接还原仓库中的 spec。

- `dist/MagnetSearch/MagnetSearch.exe` —— 图形界面主程序（onedir，双击启动）
- `dist/MagnetSearch-cli/MagnetSearch-cli.exe` —— 命令行工具
- `dist/MagnetSearch-portable.zip` —— 便携分发包（两个程序 + 使用说明）
- `dist/MagnetSearch-headless-addon.zip` —— **可选**组件包：要用 JavDB 登录/无头浏览器模式才需要，
  解压出的 `headless_addon` 文件夹放到 `MagnetSearch.exe` 同级目录即可

说明：UI 内嵌爬虫管线（线程方式），exe 内无 Python 解释器可调，`python -m` 子进程方案仅存在于源码模式。注意 onedir 版不可单独移动 exe，需整个文件夹一起分发；Windows Defender 对未签名 PyInstaller 程序偶有误报，属正常现象，代码签名证书为 M3 待办。

## 合规与免责声明

> ⚠️ 本工具包含成人站点检索能力（JavDB/MissAV 入口），仅限成年人使用。

蛛丝马迹 / TraceWeave 是一个**本地运行、无账号、无遥测**的互联网信息检索工具。
使用前请仔细阅读以下条款，使用即表示你已理解并同意：

### 合法使用
- 本工具仅提供磁力 / eD2K 链接的**检索**与由你主动发起的**下载**能力，本身不托管、
  不上传、不存储任何内容文件，也不推荐任何特定资源。
- 请**仅对你拥有版权或获得合法授权的内容**使用下载功能。未经授权下载、传播受版权
  保护的内容可能违反你所在地区的法律，由此产生的一切责任由使用者自行承担。
- 本工具**不适用于**任何违法用途；开发者不支持、不鼓励侵犯知识产权、传播违法内容、
  恶意刷量或 DoS 的行为。

### 成人内容与未成年人
- 成人站点检索功能仅限合法年龄用户使用，未成年人禁止使用；请使用方遵守当地法规。

### 站点服务条款与爬虫礼仪
- 对目标站点的访问须遵守其 robots.txt 与服务条款；本项目不鼓励绕过访问控制。
- 内置适配器中的反爬兼容仅为维持公开接口可用性；使用者须自行判断合规性并承担法律责任。
- 工具内置合理限速（DHT 默认 150 包/秒、单源超时与失败熔断），请勿用于高频抓取或灌水。

### 隐私与本地数据
- 无遥测、无账号；搜索词、历史、收藏、下载任务、浏览器登录 Cookie 仅存本机 `data/` 目录。
- **请勿分享 `data/` 或 `browser_profile/` 目录**——其中包含可能敏感的本地数据与会话凭证。
- 自动代理探测只读取本机代理设置与本地端口，不上传任何用户数据。

### 工具中立性
- 本工具仅提供检索与传输能力，不审查、不推荐、不保证任何资源的内容与合法性；
  开发者对使用者如何使用本工具不承担任何责任。

## 开发

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest tests/ -v
```

路线图见 [ROADMAP_v3.md](ROADMAP_v3.md)（v3.0 品牌重塑与多维检索平台演进）与 [TECH_DESIGN.md](TECH_DESIGN.md)（历史架构设计）。
