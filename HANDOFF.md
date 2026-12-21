# MagnetSearch 项目交接文档（HANDOFF）

> 本文档最初由上一个 agent 会话生成于 2026-09-12。
> **2026-09-12 二次交接**：新会话完成了一次全量审查 + 修复，见 §10。
> **2026-12-10 三次交接**：接手审查 + 缺陷修复 + 单源硬超时，见 §18。
> **2026-12-21 四次交接**：接手审查，核对 git log 发现 §18 的待办清单当天已被后续 4 次未回写文档的提交清掉大半，见 §19（**最新状态看这里**）；清理仓库误提交的日志文件；开始规划 v2.0 架构优化。
> ⚠️ 项目已从 K: 盘迁到 **I:\vibecoding\magent**，§2 的旧路径已同步更新。
> 先看 §19（本次改了什么 + 当前真实待办）、§2（环境路径）。

---

## 1. 项目是什么

**MagnetSearch**：Windows 桌面磁力链接搜索聚合器（PySide6），纯本地、无遥测。
核心边界（v2.0 起）：提供磁力/eD2K 资源检索，并内置磁力链接下载能力（基于 libtorrent，`magent/downloader.py`）；ed2k 链接通过转交本机已安装的 eMule/aMule 完成下载，本项目不自行实现 ed2k 文件传输协议。用户对所下载内容的合法性自行负责。（字幕 .srt 下载维持原状，属用户明确需求）

### 功能全览（全部已实现并验证）

| 功能域 | 入口 | 说明 |
|---|---|---|
| 多源磁力搜索 | 主界面搜索框 | 并发聚合「海盗湾(apibay) + 无极磁链(0cili)」本地索引；中文查询自动经 MyMemory 翻译桥转英文查 TPB；结果按 infohash 去重合并入库 |
| 本地 DHT 索引 | 「启动爬虫」按钮 | 自建 DHT 爬虫（阻塞 socket + select 门控，**刻意不用 asyncio**，见 §6 之 1），被动嗅探 + 主动路由表爬取 + node ID 每 240s 轮换；元数据靠 libtorrent `upload_mode` 只取元数据不下载内容 |
| 继续搜索 | 「继续搜索」按钮 | 无极磁链换英文译名再挖一轮（实测该站**不支持 `&p=` 翻页**，同参数各页内容相同）|
| JavDB 番号搜索 | 「JavDB」按钮 → 独立窗口 | 三列表源（搜索/🔥每日热榜/🆕每日新片，支持有码/无码分类过滤）；封面列表 + 详情磁力表（名称/大小/日期/标签/一键复制）+ 预览图条（点击看大图）+ 评论 + 🔑登录（Playwright 持久化会话） |
| MissAV 跳转 | JavDB 窗口「🔗 MissAV」按钮 | 用当前搜索词在系统浏览器打开 `https://missav.ws/search/<词>`；输入框为空时回退到当前选中行的番号 |
| 字幕搜索 | 「字幕搜索」按钮 | 三源并发：SubHD（20条中文字幕）/ 射手网伪(assrt) / SubtitleCat（**直链下载 .srt 全自动**，中文自动翻译）；SubHD/assrt 的下载需登录→点「下载」自动打开其下载页 |
| 所有网站 | 「⭐ 所有网站」下拉 | 勾选式站点列表（QWidgetAction+QCheckBox），一键在真浏览器中同时打开勾选站点（自动带当前关键词的搜索 URL）；含 JavDB(番号搜索) |
| 源健康检查 | 「源健康检查」按钮 / CLI `health` | 并发探测：✅可用/⚠JS挑战/⚠CF盾/⚠结构变化/❌不可达 + 延迟；含候选站点监控 |
| 主题 | 底部「🌙/☀️」按钮 | 黑白双色「黑丝(女仆)/白丝(护士)」主题即时切换（QSS 在 theme.py）|
| 全局代理 | 设置 → 网络代理 | 所有 HTTP 请求 + 无头浏览器走代理（**已实测路由生效**）；用于被墙站点 |
| 应用图标 | ⭐ | 自绘女仆蝴蝶结 SVG → icon.ico，多尺寸，窗口图标 + exe 图标 |
| 其它 | ⭐ | 搜索历史/收藏/导入磁力文件/导出 CSV·JSON/whatslink 预览图/SETTINGS |

---

## 2. 环境关键路径（⚠️ 必读！）

```powershell
# Python 不在 PATH！统一用完整路径（本机装的是 3.12.10 用户级安装）
$PY = "C:\Users\candi\AppData\Local\Programs\Python\Python312\python.exe"

# Git Bash 下
PY="/c/Users/candi/AppData/Local/Programs/Python/Python312/python.exe"

# 工作目录
I:\vibecoding\magent

# 运行
$PY -m pytest tests/ -q          # 测试 162 个，全离线，~5s
$PY -m magent.ui                 # 源码模式 UI
$PY -m magent crawl --duration 60
$PY -m magent health             # 源健康检查 CLI
```

- **已装依赖**：libtorrent 2.1.1、PySide6-Essentials 6.11、playwright（Chromium 内核已 install）、curl_cffi、pillow、pyinstaller 6.22、pytest
- **用户机器上的 Clash 代理端口：`127.0.0.1:7897`**（Clash Verge 新默认，不是 7890）——开发测试时用 `set_proxy("http://127.0.0.1:7897")`
- 数据目录：源码模式 `I:\vibecoding\magent\data\`；打包版 `%LOCALAPPDATA%\magent\`
- Playwright 浏览器内核：`%LOCALAPPDATA%\ms-playwright\`（chromium-1234 已装了）
- 注意：Git Bash 里的 `curl` 走 schannel 需要 `--ssl-no-revoke`；GitHub 直连可用 API

---

## 3. 代码结构地图

```
magent/
├── bencode.py      # Bencode 编解码（自研，严格校验防畸形包）
├── magnet.py       # Magnet URI 解析/构造（btih hex/base32 + btmh v2）
├── krpc.py         # KRPC 消息 + compact 节点编解码（BEP-5）
├── dht/spider.py   # DHT 混合爬虫（阻塞socket+select；详见 §6 之 1）
├── metadata.py     # libtorrent 元数据抓取线程（upload_mode，见 §6 之 4）
├── storage.py      # SQLite/FTS5(trigram) 存储；DB 即元数据抓取任务队列
├── pipeline.py     # 线程编排：Spider线程+DbWriter线程+MetadataWorker+stats写盘
├── health.py       # 健康检查共享逻辑 + BROWSER_SITES 站点清单（含搜索URL模板）
├── subs.py         # 字幕三站适配器（SubHD/assrt/SubtitleCat）
├── javdb.py        # JavDB 适配器（search/ranking/new_releases/detail/fetch_image）
├── zh2en.py        # MyMemory 免费翻译桥（中文→英文，磁盘缓存 data/zh2en.json）
├── thumbs.py       # 预览图：whatslink.info API（按infohash）→ TVMaze（按标题）
├── headless.py     # Playwright：无头渲染 + 持久化登录会话（见 §6 之 5）
├── theme.py        # 深色 QSS + 浅色 QSS + apply()
├── config.py       # 配置（DEFAULTS + data/config.json 覆盖；frozen 路径切换）
├── cli.py          # crawl/search/import/stats/health/export
├── sources/
│   ├── base.py     # SearchSource 基类：_http_get/http_get_bytes（代理感知+重试）、probe()、search_more()
│   ├── apibay.py   # TPB JSON API（**中文查询必须翻译**，无匹配时API退化返回最新列表）
│   ├── zero_cili.py# 无极磁链（唯一国内可直连引擎，4镜像：0cili.org/.com/cili.uk/wuji.me）
│   ├── rotating.py # 共享基类 RotatingSiteSource + parse_result_links（被 protected_sites.py/btsow.py 依赖）；老王磁力/SkrBT 专属适配器已于 2026-12 删除
│   └── btsow.py    # BTSOW（已下架！JS门禁）
└── ui/
    ├── main_window.py   # 主窗口（搜索/结果树/预览面板/底部按钮/设置）
    ├── javdb_window.py  # JavDB 独立窗口
    ├── subs_dialog.py   # 字幕搜索对话框
    └── health_dialog.py # 源健康检查对话框
tests/               # 70 个离线测试（pytest，全部不打真实网络）
magent/assets/       # icon.svg/png/ico（女仆蝴蝶结，自绘）
run_ui.py            # PyInstaller 入口（含 --install-browser 分支）
entry_cli.py         # PyInstaller CLI 入口
```

---

## 4. 构建与打包

```bash
# ！！！先杀残留进程，否则 libtorrent.pyd 被锁 → PermissionError
taskkill //F //IM MagnetSearch.exe 2>/dev/null

# UI exe（oneDir，含 playwright+curl_cffi，约 216MB）
# 同样建议用 spec 构建：$PY -m PyInstaller --noconfirm --clean MagnetSearch.spec
$PY -m PyInstaller --noconfirm --clean --windowed --icon "magent/assets/icon.ico" \
  --name MagnetSearch --add-data "magent/assets;magent/assets" \
  --collect-all libtorrent --collect-all playwright --collect-all curl_cffi run_ui.py

# CLI exe（oneDir，约 34MB）
# ⚠️ 必须用 spec 构建：命令行参数会重新生成 spec 并覆盖 excludes=['playwright']
$PY -m PyInstaller --noconfirm --clean MagnetSearch-cli.spec

# 便携包（使用说明.txt 要先拷进两个目录，否则不会被包含）
powershell Compress-Archive -Path 'dist\MagnetSearch','dist\MagnetSearch-cli' \
  -DestinationPath 'dist\MagnetSearch-portable.zip' -Force
```

- **构建后必须核对时间戳**：链式命令曾出现 PyInstaller 步骤被静默跳过（疑似被杀进程干扰）
- exe 验证方式：`QT_QPA_PLATFORM=offscreen` 起进程后 10-12s 查存活
- **`--install-browser` 验证**：`MagnetSearch.exe --install-browser` 必须**退出码 0 且立刻退出**；
  若它挂住不退出，说明又走了 GUI 分支了（参数名不匹配的老 bug）
- ✅ **dist 已与代码同步**（2026-09-13 16:18）：UI 16:15 / CLI 16:17 / zip 16:18

---

## 5. 网络与站点情报（最值钱的侦查成果）

### 源站现状（2026-09-12 实测，本地/用户机器）

| 站点 | 状态 | 关键技术细节 |
|---|---|---|
| **无极磁链 0cili** | ✅ 直连可用（唯一国内可直连引擎） | 4 镜像轮换；列表服务端渲染；**详情磁力在 /a/{code} 页**；**不支持 `&p=` 翻页**（各页内容相同）；磁力行有 data-size |
| **海盗湾 apibay** | ✅ 直连可用 | JSON API `q.php?q=`；中文查询无匹配时**退化返回最新列表**（必须做相关性过滤）；无分页 |
| **JavDB** | 🚫 本机 TCP 被墙 → **挂代理可用**（用 Clash 7897 实测通） | 搜索/详情服务端渲染；**游客可见磁力**（item 块带 data-size/data-date）；预览图在 `preview-images` 区（tile-item 大图 + thumbs 缩略图，samples/_s_与_l_ 配对）；评论 guest 不可见；**磁力详情部分内容需登录**→ 已实现 Playwright 持久化会话登录 |
| SubHD | ⚠️ 网页可达但下载需登录 | prepare-download API `POST /api/sub/prepare-download`（JSON {sid}+**Sec-Fetch-\* 头**）返回 /down/{sid}，但落登录墙；结果解析：`href='/a/{code}'` 在「搜索结果」标记之后 |
| 射手网伪 assrt | ⚠️ 可达，下载需登录 | 结果行：`href="/xml/sub/{cat}/{id}.xml"` + title 属性；详情 `/sub/{id}.html` |
| BTSOW | 🚫 JS 门禁 | 域名发布页 tellme.pw/bts → btsow.com/.live/.icu；搜索页由 JS 渲染 |
| 老王磁力/SkrBT | 🚫 CF turnstile + WAF | 挑战页 rdata=反转base64(JSON域名)；headless 过不了 turnstile；**轮换域名已过期指向他人主页** |
| 磁力猫/磁力狗 | 💀 域名死亡 | DNS 不解析 |
| whatslink.info | ✅ 可用 | **magnet.pics（磁力印象）背后的截图 API**：`/api/v1/link?url=<magnet>` → screenshots[{screenshot}]；未索引返回 type=UNKNOWN |
| MyMemory 翻译 | ✅ 可用 | `api.mymemory.translated.net/get?q=&langpair=zh-CN|en` 免费无Key；谷歌系翻译全被墙 |
| MissAV | ⚠️ 仅 `/search/` 可抓 | `https://missav.ws/search/<词>` 返回真实结果页（200，153KB）；但根路径与 `/en/` `/cn/` 前缀 **403**（CF 拦非浏览器 TLS 指纹）。故只做「系统浏览器跳转」按钮，不做抓取 |

### 各站反爬机制总结（选源前必读）
1. **国内磁力站现状**：全部转向「SPA 壳页 + JS 挑战/reCAPTCHA/CF 盾」，无头 Chromium 过不了 CF turnstile（实测卡 24s）；0cili 是唯一例外。
2. **图片 CDN（jdbstatic 等）认 urllib TLS 指纹**：页面能抓、图片握手被拒 → 必须用 curl_cffi（Chrome 指纹）或 Playwright request 上下文。
3. **BTSOU 类软件**的中文搜索能力来自自建 DHT 索引 + 私有 API——本项目的爬虫就是同思路。

---

## 6. 已踩过的坑（调试经验，防止重蹈）

1. **⚠️ asyncio Proactor 限速失效（最重要）**：Windows ProactorEventLoop 在 UDP 高收发下 timer 被 I/O 完成事件提前唤醒——实测 `asyncio.sleep(6.7ms)` 平均 0.009ms 返回，发包飙到 47000/s。**已弃用 asyncio**，spider 改阻塞 socket + select 门控。勿改回去。
2. **⚠️ Playwright 同步 API 线程亲和**：sync_playwright 的初始化与所有页面操作必须在同一线程（greenlet 报 "Cannot switch to a different thread"）。headless.py 所有 playwright 操作都串行提交给专用单线程 `_exec`。
3. **libtorrent 2.1 API 变更**：`settings_pack` 类已移除 → 用 `lt.session()` + `ses.apply_settings(dict)` + `add_dht_router()`（会有 DeprecationWarning，忽略）。
4. **元数据抓取**：`atp.flags |= lt.torrent_flags.upload_mode`（不下载 payload）；alert 类别用 `status_notification`（2.1 中 metadata_notification 已合并）。
5. **asyncio sendto 不支持主机名**：DHT bootstrap 域名必须预解析成 IP（`resolve_routers()`）。
6. **事件 tag 不要带 URL**：PySide 自定义 Signal 的 tag 字符串含 URL 时，冒号切分会撞上 "https:" —— 预览图事件改用 payload 元组传递。
7. **测试 mock 层级**：zh2en 模块内部调 `SearchSource._http_get`（类属性）——mock 必须打在**基类**上（`patch.object(Src.__mro__[1], "_http_get")`），打实例上会静默走真实网络（测试偶发失败的根源）。
8. **urllib 图片下载**：URL 含空格会 `InvalidURL` → 路径必须 `urllib.parse.quote`。
9. **jdbstatic CDN 认 urllib TLS**：图片抓取走 `javdb.fetch_image()`（urllib → curl_cffi 回退，带代理）。
10. **PyInstaller 链式构建静默跳过**：长链命令里 PyInstaller 步骤可能不执行——构建后必须核对 exe mtime。
11. **exe 带 curl_cffi**：需 `--collect-all curl_cffi`（含 libcurl DLL），已验证打包。
12. **zhangfeidezhu.com 等导航站由 JS 渲染**，直接抓 HTML 拿不到站点列表。
13. **⚠️ 不要用 PowerShell 的 `Set-Content` 改本仓库的 UTF-8 文件**：Windows PowerShell 5.1 默认按 ANSI(GBK) 读写，会把中文逐字节破坏成 `?`（实测一次 `-replace` + `Set-Content` 毁掉 658 个字符，且**无备份可恢复**）。改文件一律用 `edit`/`write` 工具。

---

## 7. 当前状态与待办

### 测试状态
- **162 个测试全绿**（覆盖 bencode/magnet/krpc/storage/sources×12/subs/thumbs/zero_cili/javdb/ed2k/JavDB窗口/导出/硬超时）
- 已修复：翻译桥测试的 mock 层级问题（曾偶发失败）

### ⭐ 立即待办（接手后先做）——已于 2026-09-12 二次会话完成，详见 §10
1. ~~重新构建 exe + zip~~ → **已完成**：exe 19:55 重建并离屏验证存活，zip 19:56 重打包，冻结产物内的字节码已核验含全部修复。
2. ~~重建命令见 §4（记得先 taskkill）~~ —— 命令仍有效。

### 未完成/待确认
- ~~**srt 封装进视频**~~ → **用户 2026-09-12 明确表示不再需要，已取消**（相关路线图一并删除）
- **JavDB 登录后的完整能力**：登录流程已实现但用户尚未反馈实测结果；若登录后磁力/评论仍缺失，检查 profile 会话是否被 CF 挑战
- 预览图：部分影片本身无预览图（站点数据如此），已做占位提示

### 构建遗留问题
- exe 216MB 偏大（playwright driver ~100MB）——可考虑把无头能力拆成可选组件
- 未做代码签名（Defender 可能误报）
- CLI exe 未打包 playwright（CLI 无此需求）

---

## 8. 路线图（用户提过/讨论过的想法）

1. ~~srt 封装进视频~~ → **用户 2026-09-12 明确表示不再需要，已取消**
2. 更多源：用户给可用域名即接入（适配器 ~40 行，继承 SearchSource）
3. 无头浏览器方案保留（headless.py 完整），但 CF turnstile 对抗性价比低，不主动做
4. 源健康检查页已可监控候选站点复活状况
5. ~~字幕下载后自动检测同目录视频智能配对封装~~ → 与 srt 封装一并取消

---

## 9. 对话历史时间线（压缩版）

1. **磁力站推荐** → 用户问国内外磁力站（生态调研的起点）
2. **项目启动** → 用户给了「磁力搜索软件研发专家」角色卡 → 需求确认（Python+libtorrent+PySide6/混合爬取/自动元数据/Windows 优先）→ M1 原型：环境搭建（装 Python 3.12）→ 全模块实现 → 修复 libtorrent 2.1 API/asyncio 限速失效/bootstrap 域名三坑 → 真实网络验证（DHT 收包 5 千、元数据闭环 Sintel 123MB）→ 23 测试
3. **exe 打包** → PyInstaller onedir → exe + 便携 zip；UI 改内嵌管线（exe 无解释器）；数据目录改 %LOCALAPPDATA%
4. **搜索源聚合** → 用户给 BTSOU 截图对比 → 实现 sources 插件架构 + 所有网站菜单；探明 0cili 可用、其余被墙
5. **中文源扩展 + 预览图** → 0cili 接入（4 镜像，两段式抓详情）；heimabo reCAPTCHA/磁力猫磁力狗域名死亡如实说明；whatslink 预览图链路
6. **exe 构建** → 冻结适配三处（config 路径/内嵌管线/入口脚本）
7. **JavDB 窗口 + 登录 + 分类** → 本轮：三列表源、磁力表、大图/预览/评论、🔑登录（持久化会话）、全部分类过滤、代理支持
8. **字幕搜索** → 三站适配器 + 对话框 + 直链下载
9. **杂项** → 蝴蝶结图标、双主题、继续搜索、健康检查、全局代理

---

## 10. 【2026-09-12 二次交接】本次审查与修复记录

### 修复的 24 个真实 bug（全部是"看着能跑，用到就炸"的运行时错误）

| # | 位置 | 症状 | 根因 |
|---|---|---|---|
| 1 | `sources/apibay.py` | **英文多词查询得 0 结果**（中文查询因翻译后仍带空格也受影响） | 用 `quote()` 生成 `%20`；apibay 的 `q.php` 对 `%20` 间歇性返回哨兵行 `"No results returned"`。改用 `urlencode`（`+` 编码）：`"wandering earth"` 0 条 → 60 条 |
| 2 | `sources/apibay.py` | 哨兵行会作为 `000…` 的假种子入库 → 永远抓不到元数据的僵尸任务 | 增补全 0 infohash 过滤 |
| 3 | `ui/javdb_window.py:394` | 死代码 | `self._render_search()` 被调用但从未定义（`_search_task` 发的是 `list:search:` 前缀，走 `list:` 分支，该分支不可达）。已删除，并给 `search` 补上"搜索结果"表头 |
| 4 | `ui/javdb_window.py:51` | **JavdbWindow 完全无法打开**（`NameError: QComboBox`）| 缺 `QComboBox` 导入 |
| 5 | `ui/javdb_window.py:52` | **JavdbWindow 完全无法打开**（`AttributeError: 'str' object has no attribute 'addLayout'`）| 循环变量 `v` 覆盖了同名布局变量 `v = QVBoxLayout(self)`。改成 `val` |
| 6 | `ui/javdb_window.py:64` | **点「🔑 登录」立刻 `AttributeError`** | 登录按钮存成局部 `login_btn`，却用 `self.login_btn` 读取 |
| 7 | `ui/javdb_window.py:262` | **登录回调 `AttributeError: _last_row`**（没点过表格就登录） | `_last_row` 只在点击行时赋值，补进 `__init__` |
| 8 | `headless.py:240` | **登录流程必崩 `NameError: time`** | `time` 未导入 |
| 9 | `ui/subs_dialog.py:118` | 字幕下载让**整个窗口卡死**（网络阻塞在 GUI 线程）| 下载丢 `ThreadPoolExecutor`，结果经 `dl_done` 信号回 GUI 线程 |
| 10 | `headless.py:91` × `run_ui.py:5` | **打包版"安装内核"按钮只是又开一个主窗口，什么都没装** | 传的是 `install-browser`，入口判的是 `--install-browser`，差一个前缀 `--` |
| 11 | `headless.py`（缺函数）| **打包版点「登录」必崩** `Executable doesn't exist at ...\.local-browsers\chromium-1234\...\chrome.exe` | playwright 自己在 `_transport.py` 里 frozen 时 `env.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")` → 指向包内 `.local-browsers`；而 `playwright install` 写的是 `%LOCALAPPDATA%\ms-playwright`。**两者不一致**。因为是 `setdefault`，导入 playwright **前**先设好该变量即可统一（`_pin_browsers_path()`）|
| 12 | `ui/javdb_window.py:249` | 便携版用户无内核时**无路可走** | `ensure_browser_async()` 早已写好但**从未被任何 UI 调用**（死代码）；提示还让用户跑 `playwright install`——打包版无 python 跑不了。现在点「登录」会自动下载内核，成功后续接登录，失败如实报错 |
| 13 | `sources/__init__.py` 注释 / `使用说明.txt` | 文档与实测不符 | 原文说老王磁力/SkrBT/BTSOW"家庭宽带通常可用"，实测三者 `search()` 均 0；且 health 的"✅ 可达"只代表首页通。已按实测改正 |
| 14 | `MagnetSearch-cli.spec` | CLI 包白胖 102MB（135.7MB → 33.7MB）| spec 的 `excludes` 是空的，playwright driver 被打进 CLI；而 CLI 链路根本不导入它。加 `excludes=['playwright']`。**注意必须用 spec 构建**，用命令行参数构建会重新生成 spec 覆盖此设置 |
| 15 | `headless.py:_pw_is_context_alive` | **登录后软件「没变化」，再点「登录」无反应** | `launch_persistent_context` **自带一个 `about:blank` 页**：实测打开后 `len(pages)==2`、用户关掉登录页后 `len(pages)==1`。而判定写的是 `len(pctx.pages) > 0` → **恒为真** → 等待循环空转满 600 秒才超时，`on_done` 回调在用户关窗后长达 10 分钟不触发。界面因此：按钮一直禁用（"无反应"）、状态栏不变化（"没变化"）。改为判"登录页已关且只剩空白页" |
| 16 | `ui/javdb_window.py` | 登录**成功也看不出来** | 全窗口没有任何登录态显示：登录完成后除状态栏一行字以外毫无视觉变化，且 `_on_row_clicked` 只在**点过表格后**时才刷新。新增 `_refresh_login_btn()`：启动即按本地 cookie 显示「✅ 已登录」/「🔑 登录」，登录回调后立即刷新 |
| 17 | `headless.py:_cookies_saved` | 启动就显示「✅ 已登录」，实际没登录 | 判据用了 `_jdb_session`，但**实测空白 profile 匿名访问 javdb.com 时 Chromium 自己就会写下** `_jdb_session/list_mode/locale/theme`。只有 `remember_me_token` 是登录后才有的（空白 profile 对照实测确认）|
| 18 | `headless.py:session_login` | 用户必须**自己猜到**要关浏览器窗口 | 改为轮询浏览器内 cookie：登录成功即自动收尾关窗，用户直接回软件即可；提前手动关窗也算完成 |
| 19 | `headless.py:_ensure_pctx` | 登录窗口可能被**当场关掉** | 详情页取数会走 `session_get_html` → `_ensure_pctx(headless=True)`，而该函数在模式不同时 `close()` 旧上下文 → 把用户正在登录的可见窗口关掉。加 `_login_active` 保护 |
| 20 | `javdb.py` / `ui/javdb_window.py` | **评论永远 0 条**（与登录无关）| 详情页评论是懒加载的：只有空壳 `<div id="reviews" style="display:none">`，真实内容在 fragment 端点 **`/v/{code}/reviews/lastest`**（实测 5.2KB 真短评）。且 UI 只在"磁力/预览也全空"时才走会话路径 → 有磁力的页面永远取不到评论。新增 `fetch_comments()` 并独立调用 |
| 21 | `javdb.py:parse_detail` | **海报永远显示不出来** | 正则写成 `<img ... class="video-cover" ... src="…">`（class 在前），而实测页面是 **`<img src="…" class="video-cover">`（src 在前）** → `cover` 恒为空串。改为按整个 `<img>` 标签匹配再取 `src` |
| 22 | `ui/javdb_window.py:129` | **预览图一张都看不见**（但已下载成功） | `setWidgetResizable(False)` 让 QScrollArea 只在 `setWidget` 那一刻采纳 sizeHint，而那时 holder 是空的——**实测卡在 `0x4`**，之后 `addWidget` 的缩略图全被布局压成 **`0x0`**。改 `True` 后实测每张 123x92 |
| 23 | `ui/javdb_window.py:_on_evt` | **点大图没反应** | `dlg = QDialog(self); dlg.show()` 用的是**局部变量**，函数返回后即被 Python 回收——实测 `topLevelWidgets()` 里一个都不剩。必须存到 `self._big_dialogs` 上 |
| 24 | `ui/javdb_window.py:_show_big` | 海报没加载好时点它**静默无反应** | `url` 为空时直接 `fetch_image("")` 失败且不提示。改为提示"还没加载好"，并优先用内存缓存（`_MEM_COVERS`/`_MEM_PREVIEWS`）避免重复请求 |

> bug 21/22/23/24 说明：这四个都是**只在真窗口/真页面才暴露**的问题，离屏测试与"直接调函数"试探都测不出来。
> 教训：`QPixmap.isNull()==False` 只证明**图片拿到并解码了**，不证明**用户看得见**——必须查控件的实际宽高与窗口是否真的存活。

> bug 20 说明：用户反馈"登录后还是没变化"，一半原因在此——**评论本来就不需要登录**，只是从没被正确抓取过。
> 实测同一详情页匿名/登录抓取磁力条数**完全相同**（如 Eb4KY9 都是 16 磁力/11 预览），所以「登录后可看到全部磁力」这个提示语是**不准确的**，真正需要登录的是**评论**（且是懒加载端点）。

> bug 17/18/19 说明：登录能力本身没问题（cookie 正确落盘、会话可用），坏的是**判定、交互与上下文管理**。
> 一个教训：**验证要用副本**——直接对运行中的 profile 做 Playwright 验证会因拿不到锁而读到匿名状态，我因此一度误判"未登录"。

> bug 4/5/6/8 说明：**JavDB 窗口和登录功能此前根本没能跑起来过**——上一个会话的"已实现"未经验证就写进了文档。这正是待办 #2「JavDB 登录后完整能力」一直没反馈的原因。bug 10/11/12 则是**打包版特有**：源码模式全绿，一打包就废。

### 新增功能：搜索源 2 → 5（2026-09-13）

背景：用户要"更多磁力站"。**瓶颈从来不是代码**——插件架构早就在（每个源 40-80 行），
而是找不到**真能抓回结果**的站点：`rotating.py`/`btsow.py` 两个适配器早已写好，
但站点被 WAF/JS 挡住、`search()` 恒 0，所以一直没进 `SOURCES`。
本轮先做可达性侦查（24 个候选站 × 直连/Clash 代理两路并发探测），再按"实测有结果"接入三个。

| 源 | 接口 | 为什么值得接 | 实测 |
|---|---|---|---|
| **Nyaa** `nyaa.si` | RSS | `<nyaa:infoHash>` **直出 infohash**，无需抓详情页（对比 0cili 必须两段式）；日系/动漫索引强 | `one piece` 75 条、`流浪地球` 9 条，hash/size/seeders 齐全 |
| **動漫花園** `share.dmhy.org` | RSS | 中文动漫 BT 站，中文关键词直出，一次 500 条 | `one piece` 100 条、`流浪地球` 3 条 |
| **Bitsearch** `bitsearch.to` | HTML | DHT 聚合索引，通用资源兜底 | `one piece` 20 条、`Sintel` 20 条；**必须挂代理**（直连 SSL 被断） |

实现细节（都是踩出来的）：
- 以后加源**优先找 RSS/JSON 接口**的站：结构稳定、免解析 HTML、单请求出全字段。
- dmhy 的 infohash 是 **base32**（32 位），必须过 `magnet.parse` 归一化成 40 位 hex，
  否则同一种子在 hex 源与 base32 源之间**去重失效**；其 `<enclosure length="1">` 恒为 1，**不可当体积**（填 0）。
- bitsearch 同一 hash 在页面出现两次（下载按钮 + magnet 链接）必须去重；标题里的 `&amp;` 靠 `html.unescape` 还原
  （实测 raw 页面卡片的 `?title=` 本身不转义，转义只出现在含 `&` 的标题上）。
- `base.py` 新增共用小工具 `parse_rfc822()`（RSS pubDate → 时间戳）与 `to_int()`。
- **UI 零改动**：设置里的源开关、"所有网站"菜单都是遍历 `SOURCES`/`BROWSER_SITES` 生成的，加源自动出现；
  `BROWSER_SITES` 补了这三站供浏览器一键打开。
- 新测试 `tests/test_new_sources.py` 7 条，fixture 照抄实测响应片段；每条都做过**注错验证**
  （注入对应 bug 必失败，修复后通过）——曾发现 2 条空转测试（fixture 是编的、注错后照样过）并重写。

实测两关键词合计：apibay 37 / 0cili 18 / nyaa 10 / dmhy 5 / bitsearch 20 —— **五个源都有真实结果**；
打包版 CLI `health` 确认列出 5 个源（0cili 探测偶发 HTTPError，search() 本身正常）。
测试：**70 → 77 全绿**（纯离线，~2s）。注：mikanani（无 infohash 需下载种子解析）与 acg.rip 评估后放弃。

### 新增功能：MissAV 跳转按钮（2026-09-12）
- 工具栏加 `🔗 MissAV` 按钮，用当前搜索词打开 `https://missav.ws/search/<词>`；
  输入框为空时回退到当前选中行的番号，都没有则提示而不是静默。
- 实测：`https://missav.ws/search/SONE-955` → 200，153KB，标题「sone-955的搜尋結果 - MissAV」。
- 注意：`missav.ws` 根路径与 `/en/` `/cn/` 前缀会 **403**（Cloudflare 拦非浏览器 TLS 指纹），但让用户**浏览器**打开没问题；
  `/search/<词>` 用 urllib 直接可抓，所以按钮走系统浏览器（`QDesktopServices.openUrl`）最稳。

### 新增的回归防线（`tests/test_undefined_names.py` / `test_playwright_paths.py` / `conftest.py`）

静态 + 运行时检查，**每一条都实测"重新注入 bug 会失败、修好后通过"**：
1. 未定义的名字（未导入的类/常量）——对应 bug 4、6
2. `self.X` 全仓未定义——对应 bug 6
3. Qt 窗口真构造 + 真调槽函数的离线性冒烟——对应 bug 5、7
4. 冻结模式的 `PLAYWRIGHT_BROWSERS_PATH` 必须钉到 `%LOCALAPPDATA%\ms-playwright`；安装参数与入口判断必须一致——对应 bug 10、11
5. 内核缺失时点登录必须触发下载、失败必须报错不误报成功 ——对应 bug 12
6. CLI spec 必须排除 playwright、UI spec 必须保留 ——对应 bug 14
7. **登录等待循环在"用户关掉登录页、只剩自带空白页"时必须立刻结束** ——对应 bug 15
   （用假 ctx 复刻真实页数：打开后 pages==[blank, login]，关窗后 pages==[blank]）；
8. **登录态判据必须用 `remember_me_token`**：用临时 cookie 库分别构造"匿名访客"与"真登录"，
   断言前者不判为已登录、后者判为已登录 ——对应 bug 17；
9. **登录中不得切换/关闭上下文** ——对应 bug 19；
10. **评论必须走 `/reviews/lastest` 懒加载端点，且不得绑在"整页皆空"条件上** ——对应 bug 20；
11. **海报解析必须兼容 `src` 在 `class` 之前** ——对应 bug 21；
12. **预览图条必须 `setWidgetResizable(True)`** ——对应 bug 22；
13. **大图窗口必须被持有引用（关闭后释放）** ——对应 bug 23；
14. **MissAV 按钮 URL 拼接 + 空输入回退 + 空 URL 提示** ——对应 bug 24。

测试：**51 → 70 全绿**（纯离线，~0.9s）。

### 登录 / 评论功能实测结论（2026-09-12）
- **登录一直是成功的**：cookie 正确落盘，且**都是持久 cookie**（`remember_me_token` +6d、`_jdb_session` +14d、`cf_clearance` +364d）；
- 「已登录」**只能看 `remember_me_token`**：实测**空白 profile 匿名访问就会产生** `_jdb_session/list_mode/locale/theme`；
- 匿名 vs 会话抓同一详情页，**磁力/预览条数完全相同**（Eb4KY9 都是 16/11）→ 提示语"登录后可看全部磁力"不准确；
- **评论此前恒为 0 条**：它是懒加载的，真实端点是 `/v/{code}/reviews/lastest`（实测 5.2KB，含日期/赞数）；
  修好后实测：Eb4KY9 → 3 条，3nkyKa → 3 条；
- 排查要点：**别只看"窗口关了没"**，查 `browser_profile\Default\Network\Cookies` 的 cookie 名；
  验证会话状态**必须用 profile 的副本**（原 profile 被占用时 Playwright 会读到匿名状态，导致误判）。

### 本次实测确认可用的功能
- 搜索源：apibay ✅、0cili ✅（`wandering earth` 73 条 / `流浪地球` 75 条）；
- 字幕三站：SubHD 20 条 / assrt 6 条 / SubtitleCat 30 条；**SubtitleCat 直链下载实测拿到 153KB .srt**；
- JavDB 详情：磁力 14-17 条、预览图 9-21 张、**短评 3 条**（修复后）；
- 预览图：whatslink 按 infohash 实测下载成功（TVMaze 对该片无收录，属站点数据）；
- DHT 管线：`crawl --duration 25` 收到 1220 包、入库正常；
- libtorrent 元数据：实测 Sintel 取到 `('Sintel', 129302391, 11)`；
- 存储/FTS trigram、CLI（stats/search/health/export/crawl）、四个窗口全部可构造；
- 假冻结全流程（`sys.frozen=True` + `%LOCALAPPDATA%` 数据目录 + 已登录）：海报 372x250、预览图 11/11 可见、
  磁力 16 行、短评 3 条、大图窗口存活、MissAV URL 正确 —— 全部 PASS。

### 构建产物（已与代码同步）
- `dist/MagnetSearch/MagnetSearch.exe` — 19:55，215.9MB，离屏启动 12s 存活 ✅
- `dist/MagnetSearch-cli/MagnetSearch-cli.exe` — 19:25，**33.7MB**（原 135.7MB，剔除 playwright 省 102MB），
  `stats`/`search`/`health`/`export`/`crawl` 实测全部可用 ✅
- `dist/MagnetSearch-portable.zip` — 19:56，**95.8MB**（原 132.4MB）
- 核验了冻结产物**内部的字节码**（不只是时间戳）：`apibay` 用 `urlencode` 而非 `quote`；
  `headless` 有 `PLAYWRIGHT_BROWSERS_PATH` 与 `--install-browser`、`remember_me_token` 判据；
  `javdb` 有 `/reviews/lastest` 与改动后的 cover 解析（排除 `logo`）；
  `javdb_window` 有 `_open_big_dialog`/`_release_big_dialog`/`open_missav`/`_big_dialogs`/`missav.ws`。
- ⚠️ 重建 exe 前必须彻底结束 MagnetSearch 进程，否则 `PermissionError: [WinError 5] dist\MagnetSearch`；
  同时要杀掉 magent 自己起的 chrome（`CommandLine -match 'browser_profile'`），否则 `_greenlet.cp64-win_amd64.pyd` 被锁。
- 冻结版 Playwright 实测：`--install-browser` 退出码 0（不再静默开 GUI 卡住）；
  包内**没有**生成错误的 `.local-browsers`、Chromium 能启动并渲染、持久化会话通路正常。

### §5 站点情报的两处更新
- 「老王磁力/SkrBT 轮换域名已过期指向他人主页」：2026-09-12 复测 **health 探测首页显示"✅ 可达"**，但其 `search()` 仍 0 结果（WAF/JS 门禁），故保持下架。
- **health 的"✅ 可达"只代表首页 HTTP 通，不代表该源能搜到东西**——判断源是否可用必须实跑 `search()`。

### 仍未做 / 待用户确认
- ~~srt 封装进视频~~ → **用户 2026-09-12 明确表示不需要，已从路线图移除**；
- JavDB 登录后的完整能力：bug 4/5/6/8/10/11/12 修好后才第一次真正能跑（**打包版尤甚**），需用户实测登录并反馈；
- 海报/预览图/大图：bug 21-24 已在 19:55 的 exe 中修复，待用户实测确认；
- 未做代码签名；UI exe 216MB 偏大（playwright driver ~100MB）——若要再减，可把无头能力拆成可选组件；
- ~~CLI exe 打包了 playwright 白胖 100MB~~ → **已修**：spec 加 `excludes=['playwright']`，135.7MB → 33.7MB。

---

## 11. 给新 agent 的第一句话建议

```
请先阅读 I:\vibecoding\magent\HANDOFF.md。
重点是 §18（最新一次接手审查：修了导出列错位、源重名、单源硬超时等）。
然后跑 $PY -m pytest tests/ -q 确认 162 个测试全绿。
```


---

## 11. 事故复盘：启动崩溃（2026-09-16 已修复）

**现象**：双击 exe 完全打不开，无任何窗口。源码模式同样崩溃。

**根因**：为了让结果表能按"热度"排序，我给 `torrent` 表加了 `seeders`/`added` 两列。
其中 `CREATE INDEX ... ON torrent(seeders)` 被写进了 `_SCHEMA_BASE`，而
`executescript(_SCHEMA_BASE)` 在 `_migrate()` **之前**执行——老库上
`CREATE TABLE IF NOT EXISTS` 不会给已存在的表加列，于是建索引时直接
`sqlite3.OperationalError: no such column: seeders`，**每次启动必崩**。
（全新库不会崩，所以本地测试没暴露；用户库 351 行全是老结构。）

**修法**：
- `_SCHEMA_BASE` 只保留建表与"不依赖新列"的索引；
- `seeders` 索引移到 `_migrate()` 内，在 `ALTER TABLE ADD COLUMN` 之后创建；
- `_migrate()` 对已存在的库补列，保证历史数据零丢失。

**教训（重要）**：
1. **不要在看真实用户库之前相信"测试全绿"**——测试用的都是新建库，
   而升级路径（老库迁移）必须单独测。
2. 已加回归测试 `test_migration_on_legacy_db_without_seeders`：用真正缺列的
   老库复现，锁死"迁移不得崩溃 + 数据不丢 + 索引建立"。
3. 改动涉及 schema 时，必须同时用 (a) 全新库 (b) 真实老库副本 验证启动。

**当前状态**：用户库已被新 exe 自动迁移（seeders/added 补齐、351 行完整），
UI exe 与 CLI exe 均启动正常，81 个测试全绿。


---

## 12. 「继续搜索」翻页能力（2026-09-16 已实现）

**原问题**：点「继续搜索」永远提示"没有更多结果了"。
原因有三层，都已修：

1. **只有 0cili 声明 `supports_more`**，而它的策略是"换英文译名再搜一轮"，
   结果与首轮大量重叠 → 去重后新增为 0。
2. **UI 调用 `search_more(q, timeout=...)` 根本没传 page**，而基类
   `search_more(query, page, timeout)` 的 page **没有默认值**
   → 一旦有新源声明 supports_more 就会 TypeError；页码也无法递增。
3. 按钮在"轮次已耗尽"时仍可点击 → 点了静默无反应。

**修法**：
- `base.SearchSource.search_more(query, page=1, timeout=12.0)`：page 加默认值，
  并新增类属性 `initial_pages`（首轮消耗页数）与 `more_rounds`（可点次数）。
- **Bitsearch 接真实分页**：`?page=N`，实测每页 20 条全新结果、**第 15 页仍有效且零重叠**，
  故 `supports_more=True, initial_pages=1, more_rounds=10`。
- **UI 逐轮递增页码**：`_more_page` 记录每源下一页，`_search_more_task` 把 page 传下去。
- 按钮仅在"还有剩余轮次"时可点；耗尽时明确提示"已翻到底"。

**实测**（Clash 代理）：首轮 101 条 → 连点三次继续 → +20 / +18 / +17 → **156 条**。

**各源翻页能力实测结论**（省得以后再试）：
| 源 | 翻页 | 说明 |
|---|---|---|
| Bitsearch | ✅ `&page=N` | 深层可用，每页 20 条全新；**已接入** |
| 0cili | ❌ | `&p=` 被忽略（各页同内容）；仅保留"英文译名扩展轮" |
| Nyaa | ❌ | RSS 的 `p=` 被忽略（p1/p2/p3 首条 hash 相同） |
| 动漫花园 | ⚠️ 仅 HTML | `/topics/list/page/N?keyword=` 有效，但列表页**不含 infohash**，需二次抓详情，成本高，未接入 |
| apibay | ❌ | 无分页参数 |

**新增回归测试** `tests/test_pagination.py`（8 个）：页码请求正确、页码不回退、
基类 page 有默认值、解析字段齐全（大小/热度/日期 ≥80% 覆盖）、UI 传递 page、
按钮状态、至少一个源支持翻页。
测试夹具：`tests/bitsearch_sample.html`（真实页面留档）。


---

## 13. 底部源状态栏（2026-09-16 取代两个按钮）

**需求**：源健康检查默认启动即检测；不再是「源健康检查」「所有网站」两个按钮，
改为底部常驻状态栏——直连通过=绿、需代理=黄、不通=红，带「重试」，点色点直通网站。

**实现要点**：
- `base.py`：`http_get_bytes`/`_http_get`/`probe` 全部新增 `proxy` 参数。
  - `proxy=None` 用全局配置；`proxy=""` **强制直连**（`ProxyHandler({})` 会让
    build_opener 跳过默认 ProxyHandler，从而忽略 HTTP_PROXY 等环境变量）；
  - 其他值走该代理，opener 按代理串缓存。
  - 这套参数化是为了"同一个源分别测直连与代理"，**不再用 set_proxy() 改全局状态**
    （旧做法会在探测时把用户正在用的代理改掉）。
- `health.py`：新增 `check_source(src, proxy)` 返回三态 `ok/proxy/fail`；
  `proxy_alive()` 用 TCP 探测本地代理端口；`SEARCH_URLS` 存各站搜索 URL 模板。
- `main_window.py`：`_build_health_row()` 生成色点按钮 + 重试 + 汇总；
  启动 600ms 后自动 `run_health_check()`（受 `health_check_on_startup` 控制）；
  色点左键直通网站（带当前关键词），右键菜单可批量打开"直连可用"站点或打开详细检测对话框。
  独立线程池 `_health_pool`，避免与搜索抢并发。

**关键细节**：
- 代理端口未监听时不再逐个源空试代理，直接提示「代理未运行（端口未监听）」——
  否则用户会以为是站点坏了。实测：Clash 关闭时 Nyaa/動漫花園 报红且给出该原因，
  这正是**准确**判定（当时确实不通）。
- 失败源探测较慢（被墙站要等 DNS/连接超时），故超时设 5s；检测在后台跑，
  状态栏逐个亮起，不阻塞界面。

**新增回归测试** `tests/test_health_bar.py`（12 个）：三态判定、代理未运行提示、
`proxy_alive` 真实探测、显式代理不污染全局、空代理串强制直连、按钮已移除、
启动检测默认开启、色点带关键词直通、每源都有 site_url。


---

## 14. Ultra 饱和搜索面板化 + 进度条（2026-09-18）

**用户反馈**：① 点饱和搜索没反应；② 饱和搜索时"已过滤"藏掉了大量结果（显示 2/606 条），
应解除限制；③ 要进度条；④ 饱和搜索要有独立搜索框。

**实现**：
- `ultra_dialog.py`：独立对话框 = **专属搜索框**（大号加粗）+ 大小/时间/数量选择 +
  「🚀 开始全量饱和搜索」。默认**解除限制**（显示全部结果）；
  可勾选「只显示符合大小/时间条件的结果」改为过滤显示。
- `main_window.py`：过滤状态改为 `_size_filter/_time_filter/_result_limit` 实例变量
  （原 size_box/time_box/limit_spin 控件移入对话框）；`_strict` 标志控制过滤是否生效，
  普通搜索恒为 False。新增 `QProgressBar`：
  - Ultra 期间：0→上限填充，格式「⚡ 已获取 %v / %m 条」；
  - 首轮/继续搜索期间：0,0 脉冲；
  - 空闲隐藏。`_update_progress()` 由 `_update_status`/`_on_search_done`/`_on_more_done` 驱动。
- `_on_more_done` 记录 `_ultra_last`（本轮新增数），Ultra 链据此判断饱和（0 新增即停）。

**两个 bug 与教训**：
1. `open_ultra` 构造对话框**漏传 query**——`_size_filter` 被当成关键词。
   教训：新增对话框参数时先写调用处再写签名。
2. `ultra_dialog` **漏调 `super().__init__()`**——Qt 对象未初始化。
3. 进度条不刷新：`_update_progress` 只在 `_update_status` 里调用，而 Ultra 继续轮
   的 `_on_more_done` 用自定义文案不走它 → 补调用 + Ultra 分支提到最前。

**各分支 lint 测试**（test_undefined_names）维护着 Qt 方法白名单 `_QT_BASE`，
新增对话框里用了 `setMinimumWidth` 不在名单 → 改用 `resize()`。

**实测**：wandering earth，上限 200：约 12s 饱和（248 条原始 → 显示 200 条），
进度条 0→200 填充，「已达上限 200 条」收尾。


---

## 15. 「表格空白但提示有结果」修复 + 显示全部按钮（2026-09-18）

**用户现象**：Ultra 饱和搜索 fc2，状态"共 200 条"、进度"符合条件 200/200"，
**表格却完全空白**；且要求加"显示所有结果"按钮。

**两层原因**：
1. **幽灵视图 bug**：`setSortingEnabled(True)` 时每次 `update_rows` 的
   begin/endResetModel 都会触发视图重排序，与 reset 嵌套后出现
   "模型有 200 行、表格渲染 0 行"。源码模式无列头点击时不复现——
   用户点过列头排序（我们主动提示过的功能）后才触发。
   修法：`_render_merged` 更新模型期间临时 `setSortingEnabled(False)`，
   更新完恢复；`_ultra_finish` 增加最终渲染兜底。
2. **合理的 0 条**：fc2 + 大小 20-40GB 确实无匹配（fc2 都是小文件）——
   过滤正确但观感像 bug。

**新增「显示全部结果」按钮**（按钮行）：解除大小/时间过滤与数量上限，
直接显示本次搜索抓到的全部结果（`update_rows(list(_merged))`）。
两种场景都兜底：条件选苛刻了显示 0 条时，一键看全量；幽灵视图万一再
出现时，一键强制重渲染。

**复现与验证**（关键教训：`indexAt()` 检查视口行，别只看 model.rowCount）：
- fc2 + 不过滤 + 列头排序激活：修复后 200 行正常显示 ✅
- fc2 + 20-40GB：0 条（正确）→ 点「显示全部」→ 200 条 ✅


---

## 16. 应用图标更换（2026-09-18）

用户指定 `L:\lolita.png`（洛丽塔女仆头像，200×200 RGBA）作为应用图标，
与黑白女仆主题配套。生成链：Lanczos 上采样 256×256 母版 → 多尺寸 ICO
（16/24/32/48/64/128/256）+ icon.png；旧的手绘蝴蝶结 icon.svg 已删除（无代码引用）。

**PIL 坑**：`Image.save(..., sizes=[...,(256,256)])` 会**静默跳过大于源图的尺寸**
（不自动上采样）——200px 源直接存 ICO 没有 256 帧，必须先 resize 到 256 再存。

图标三处生效：exe 文件图标（PyInstaller --icon）、窗口/任务栏
（main_window.run 里 setWindowIcon 读 icon.ico）、打包资产。构建后用
`QIcon(ico).availableSizes()` 验证 7 帧齐全。


---

## 17. 女仆主题化 UI 重构（2026-09-19）

theme.py 全面重写（原文件有两个重复的 apply()，已顺手清理）：

**设计语言**：黑白双色但不再是纯单色系——引入**缎带粉**点缀（取自洛丽塔图标的粉色蝴蝶结）。
- 黑丝（深色）：黑丝绒底 #0d0b10 × 缎带粉 #f4a8c9/#ff8fbf
- 白丝（浅色）：奶油白底 #fdf6f9 × 樱粉 #e88bb0/#ff9ec4

**装饰元素**：
- 主按钮（搜索）：**粉色渐变缎带**（qlineargradient），悬停提亮
- 表头：2px 粉色缎带下划线；表格卡片化圆角 + 粉色细网格
- 预览面板：**蕾丝感粉色虚线相框**（2px dashed + 大圆角）
- 进度条：粉色缎带圆角条
- 滚动条/勾选框/下拉箭头/菜单/工具提示：全部粉色系
- 悬停反馈：按钮悬停泛粉描边；表格行悬停粉色底
- 状态栏：斜体女仆注记风格

**特效与文案**：
- 启动**淡入动画**（QPropertyAnimation windowOpacity 0→1，420ms OutCubic）
- 开场问候：「主人，欢迎回来～ 已为您备好搜索，随时吩咐 ♡」
- 窗口标题：「🎀 MagnetSearch · 女仆的磁力搜索引擎」
- 预览占位：「主人，点选结果后
为您展示预览图 ♡」；源状态栏标题「源状态 ♡」

**坑**：QSS 里 `
`（placeholder 之类）经 Python 补丁脚本转义易穿透成真实换行——
本会话已第二次踩到，修补丁时用 chr(10)/chr(92) 显式构造。

状态色点保持语义绿/黄/红（`_CHIP_COLORS`），因 `_open_direct_ok_sites`
用样式串匹配判断，改色会破坏逻辑——待后续重构为状态字典。


---

## 18. 【2026-12-10 三次交接】接手审查 + 修复记录

### 环境与现状确认
- 项目已迁到 **`I:\vibecoding\magent`**（旧文档里的 `K:` 路径全部作废，§2 已同步）。
- 接手时：**152 个测试全绿**；仓库**没有版本控制**（本次已 `git init` + 基线提交）。
- 本机：Python 3.12.10 / libtorrent 2.1.1 / PySide6 6.11.2 / playwright 1.62 /
  curl_cffi 0.16.3 / pyinstaller 6.22.2。Clash 服务在跑，但 **7897 端口未监听**
  （所以下面的实测都是直连结果）。
- 用户库 `data/magnet.db`：779 条（760 条有名称）。来源分布：bitsearch 428 /
  apibay 217 / nyaa 70 / 0cili 43 / dht 19 / dmhy 1 / manual 1。

### 实测：源站现状（2026-12，直连、无代理）
| 源 | 可用 | 实测 |
|---|---|---|
| apibay | ✅ | `wandering earth` 60 条；冷启动首个请求可能 8s+，随后 2-4s |
| 0cili | ✅ | 8 条，两段式正常 |
| heimabo | ✅ | 10 条，单独一轮 **17.3s**（挑战 + 列表 + 串行 10 个详情页） |
| nyaa / dmhy / bitsearch / solid / knaben / yts | ❌ 直连 | 超时或 SSL 被断，需代理（与旧文档一致） |
| btsow | ❌ | 门户可达但结果恒空，单源可拖到 **60s+** |
| btmovi / heimacili | ❌ | 403 Forbidden / Cloudflare「Just a moment」 |

端到端一轮「全部源」（离线 UI + 真实网络，9 个启用源）：
**24.2s 完成，249 条结果，6 个被墙源已自动熔断**。
修复前同样的网络条件下，单个黑洞源就能把这一轮拖到 60s 以上。

### 修复的真实缺陷
| # | 位置 | 症状 | 根因 / 修法 |
|---|---|---|---|
| 1 | `ui/main_window.py: export_results` | 导出的 CSV **从「热度」列开始整体错位一列**：来源列装着扩张名、infohash 列装着时间戳 | 表头是 `COLS + ["magnet"]`（7 列），数据行写 8 个值。改为一对一的 `EXPORT_COLS`（名称/大小(字节)/类型/来源/做种数/发现时间/infohash/磁力链接），新增 `tests/test_export.py` 锁死 |
| 2 | 同上 | 多选导出时缺字段 | 同上；顺带把 seeders 纳入导出 |
| 3 | `_copy_selected` | 多选后**只复制第一行**的磁力 | 改为逐行复制、换行分隔，状态栏显示条数；抽出 `_selected_links()` 便于测试 |
| 4 | `sources/protected_sites.py` | 下拉框/源状态栏出现**两个「黑马磁力」** | heimacili 与 heimabo 同名。改为「黑马磁力(镜像)」，并加 `test_source_display_names_unique` |
| 5 | `sources/protected_sites.py` | 每次「全部源」都为两个死站白等超时 | btmovi/heimacili 实测 403/CF 盾，改 `enabled_by_default=False`（仍可在设置里勾选恢复） |
| 6 | `ui/main_window.py` 搜索 / 继续搜索 | 单个黑洞源可把一轮搜索拖到 **60s+**，状态栏长期停在「搜索中 n/11」 | 新增 `_call_bounded()` 守护线程硬超时；默认 `web_timeout + 10s`，适配器可用 `search_budget` 声明更大值（heimabo 45s / 0cili 35s）。超时按失败熔断；`tests/test_source_deadline.py` 锁死 |
| 7 | `ui/main_window.py` 源状态栏 | 健康状态判定**靠匹配 QSS 颜色字符串**（一改主题色就失效，改色即坏逻辑） | 改为 `self._health_state: dict[源id → ok/proxy/fail]`；颜色只负责呈现 |
| 8 | `ui/health_dialog.py` | 提示让用户点「🌐 源网站」按钮——该按钮早已被状态栏取代 | 改为指向底部「源状态 ♡」栏 |
| 9 | `ui/health_dialog.py` | 详细检测只有单态（只按全局代理探测），与状态栏三态不一致 | 改用 `health.check_source()`（直连→代理），状态列显示 ✅直连可用/⚠需代理/❌不通，延迟列单独提取 |

### 顺带完成的工程化
- **建立 git 仓库**：`git init` + 基线提交 `chore: baseline snapshot ...`。
  `.gitignore` 补上 `.pytest_cache/`、`.pytest_tmp/`、`pytest-of-*/`、`out/`、`.v2c/`、
  `*.log`、`tmp_*.html`。以后改代码先提交，避免再出现「无备份可回滚」。
- README 的过时描述按现状改写：「🌐 源网站」按钮、「源健康检查」按钮、
  「继续搜索只支持 0cili」、源表补齐 nyaa/dmhy/bitsearch、默认关闭的源说明。
- 测试 **152 → 162 全绿**（纯离线，~5s）。

### 仍然待办（按价值排序）——⚠️ 以下清单在当天已大半完成，见 §19 更新版
1. ~~**镜像并行竞速**~~ → **已做**（`7eb3baf`：bitsearch/solid/yts 改并发首胜）。
2. **源状态栏拥挤**：12 个色点在 1180px 宽下已接近极限，可收成「源状态 N/M」+ 弹出面板。（仍待办）
3. **打包体积**：UI 224.3MB，其中 playwright 103.5MB（含 node.exe 92MB）。
   若要减，可把无头/JavDB 登录拆成按需下载的可选组件。（仍待办）
4. **日志落盘**：目前只有 stderr，windowed exe 完全看不到。建议
   `%LOCALAPPDATA%\magent\logs\app.log` + RotatingFileHandler（排查用户问题必需）。（仍待办）
5. ~~**收藏入口**~~ → **已做**（`3188095`：favorites view）。
6. ~~**导入编码**~~ → **已做**（`3188095`：GBK import 兜底）。
7. 代码签名（Defender 误报）、Inno Setup 安装包（M3 遗留）。（仍待办）


---

## 19. 【2026-12-21 四次交接】文档同步 + 仓库清理 + v2.0 规划启动

### 发现：§18 写完当天又有 4 次提交未回写文档

git log 显示，§18 的「仍然待办」清单在 **同一天（2026-12-10）晚些时候**就被后面 4 个提交清掉大半，
但没人回来更新 HANDOFF，导致文档一直挂着已经做完的待办项：

| 提交 | 时间 | 内容 | 对应 §18 待办 |
|---|---|---|---|
| `3188095` | 18:55 | 结果内过滤、收藏视图、按做种排序、在客户端打开、快捷键、工具菜单、GBK 导入 | 收藏入口 ✅、导入编码 ✅ |
| `7eb3baf` | 18:57 | bitsearch/solid/yts 镜像改并发首胜竞速 | 镜像并行竞速 ✅ |
| `da6c4db` | 19:08 | 结果分组去重、预览面板文件清单、UI 状态持久化；修了测试间 headless 污染 | （新功能，§18 未提及）|
| `83873cc` | 19:09 | README 补充上述 UX 功能说明 + 重新打包 exe | 文档性 |

本节把 §18 清单订正为上表状态，**并把这 4 个提交的内容正式补进本文档**（此前只存在于 commit message 里）。

### 本次验证的当前真实状态
- `pytest tests/ -q` 实测 **172 个测试全绿**（~10.6s，纯离线），对应 `tests/` 目录 28 个测试文件。
- git 仓库干净，HEAD 在 `83873cc`。
- 源码结构未变：`magent/` 18 个模块 + `sources/` 10 个适配器 + `ui/` 6 个窗口/对话框。

### 本次清理
- **误提交的日志文件**：`da6c4db` 不小心把一次 pytest 运行的 `out_v.txt`（86 行）和空的 `err_v.txt` 提交进仓库（`.gitignore` 当时没覆盖这类文件名）。已 `git rm --cached` 删除并在 `.gitignore` 补上 `out_v.txt`/`err_v.txt`/`*_v.txt` 规则，防止再犯。

### 真实待办清单（订正版，§18 清单作废，以此为准）
1. **源状态栏拥挤**：12 个色点在 1180px 宽下已接近极限，可收成「源状态 N/M」+ 弹出面板。
2. **打包体积**：UI exe ~224MB，playwright 占 ~103.5MB（含 node.exe 92MB）；可考虑把无头浏览器/JavDB 登录拆成按需下载的可选组件。
3. **日志落盘**：目前只有 stderr，windowed exe 完全看不到；建议 `%LOCALAPPDATA%\magent\logs\app.log` + RotatingFileHandler。
4. **代码签名**（Defender 误报）、**Inno Setup 安装包**（M3 遗留，一直没做）。

### v2.0 规划：已启动，尚未定稿
用户提出下一步要做 **v2.0 架构优化 + 整体瘦身**。本次交接先只记录起点，具体方案留给下一轮会话定稿前先盘点现状、再出方案，避免又出现「文档写了但代码没跟上」或反过来的情况：

- **候选优化方向**（未决策，需与用户逐项确认取舍）：
  - 打包瘦身：playwright/curl_cffi 重依赖按需下载化（直接影响 UI exe 224MB → 目标可能 <100MB）。
  - 爬虫/管线：`pipeline.py` 三线程模型是否要按 TECH_DESIGN.md 的 M3 构想拆成独立进程（隔离崩溃、便于以后加 IPv6）。
  - 源适配器：10 个源里 `rotating.py`/`btsow.py` 已下架但代码保留，v2.0 可考虑归档或删除死代码。
  - 日志与可观测性：补日志落盘后，是否需要统一的错误上报/诊断导出，方便用户反馈问题。
  - 测试基线：172 个测试目前全部离线、跑在新库上；若架构调整涉及 storage schema，务必参照 §11 的教训先补「老库迁移」回归测试再动手。
- **动手前的建议顺序**：先定版本边界（v2.0 到底包含哪些模块重构，哪些只是 polish），再逐项排优先级，避免一次性大改导致长期不可回滚。


---

## 20. v2.0 第一步：打包瘦身——playwright 改为可选组件包（2026-12-21）

### 背景
§19 候选优化方向第一项。UI exe 此前 ~224MB，playwright driver 占 ~103.5MB
（主要是其内置的 node.exe ~92MB，用于驱动 Chromium 的同步 API 桥）。
代码本来就按"选装"设计——`headless.py` 的 `import playwright` 全部包在
try/except 里，`pyproject.toml` 也早把它标成 `[project.optional-dependencies] headless`，
体积问题纯粹是因为 `MagnetSearch.spec` 的 `collect_all('playwright')` 把它硬塞进了主包。

### 改动
1. **`MagnetSearch.spec`**：移除 `collect_all('playwright')`，改成 `excludes=['playwright']`
   （与 CLI spec 一致）。主 UI exe 不再内置 playwright。
2. **`magent/headless.py`** 新增 `_addon_dir()` / `_ensure_addon_on_path()`：
   - `_addon_dir()`：冻结模式下返回 `exe 所在目录/headless_addon`（存在才返回，否则 None）；
     源码模式恒返回 None（不需要，系统环境里装好的 playwright 直接能用）。
   - `_ensure_addon_on_path()`：若该目录存在且不在 `sys.path` 里，插到最前面。
   - 在每个懒加载的 `import playwright` / `from playwright...` 前都插了这个调用
     （`is_available()` / `ensure_browser_async._run()` / `_task()` / `_ensure_pctx()`），
     因为这些 import 散落在各函数里，模块加载时调一次不够。
   - `is_available()` 在冻结模式下 ImportError 的提示语改为指引下载组件包，但**保留了
     "未安装 playwright"这个子串**——`ui/javdb_window.py:open_login()` 靠这个子串判断
     "不可自动修复，直接报错"而不是误触发一次注定失败的"自动下载"，改措辞不能把判断逻辑带崩。
3. **`run_ui.py`**：`--install-browser` 分支在 import playwright 前也调
   `_ensure_addon_on_path()`，并把 `from playwright.__main__ import main` 包进
   try/except，缺组件包时给出清晰的中文提示而不是裸 ImportError 堆栈。
4. **新增 `build_headless_addon.py`**：`pip install --target dist/headless_addon playwright`
   后打包成 `dist/MagnetSearch-headless-addon.zip`。不用再开一个 PyInstaller spec——
   组件包只是个能被 `sys.path.insert` 的纯 Python 包目录，不需要生成可执行文件。
5. **README.md**：更新「无头浏览器模式」与「打包为 exe」两节，说明新的两件套分发
   （主程序 + 可选组件包）。

### 分发方式的变化
- 只用磁力搜索/字幕搜索/JavDB 浏览（不登录）的用户：体验不受影响，主 exe 更小。
- 要用 JavDB 登录 / BTSOW 等无头浏览器模式的用户：额外下载
  `MagnetSearch-headless-addon.zip`，解压出的 `headless_addon` 文件夹放到
  `MagnetSearch.exe` 同级目录。Chromium 浏览器内核本身一直就是运行时按需下载到
  `%LOCALAPPDATA%\ms-playwright`，与这次改动无关，体积不受影响。

### 回归测试
`tests/test_playwright_paths.py`：
- 原 `test_ui_spec_still_collects_playwright`（断言"必须收集"）**替换**为
  `test_ui_spec_excludes_playwright`（断言"必须排除"）——这是本次架构决策的直接反转，
  旧测试的存在本身就是为了防止这次改动，必须同步改写而不是删掉了事。
- 新增 `test_addon_dir_*`（目录探测：存在/不存在/非冻结）、
  `test_ensure_addon_on_path_inserts_and_is_idempotent`（插入 sys.path 且不重复插入）、
  `test_is_available_message_keeps_substring_for_frozen_addon_missing`（措辞子串不能被
  优化掉，否则 UI 的分支判断会跟着错）。
- 测试：**172 → 177 全绿**（纯离线，~8.8s）。

### 尚未做（本次只完成瘦身本身，未实际构建验证体积）
- 未实际跑一次 `PyInstaller --clean` 重新构建 exe 核对真实体积下降数字（预计
  ~224MB → ~120MB 左右，libtorrent + PySide6 + curl_cffi），**下一次交接前应补上
  这一步并把实测数字写回本节**。
- 未实际跑 `build_headless_addon.py` 验证组件包能生成、解压后 JavDB 登录流程在
  假冻结环境下真的能找到 playwright（参照 §10 "假冻结全流程"的验证方法）。
- `.gitignore` 的 `dist/` 已忽略，`dist/MagnetSearch-headless-addon.zip` 不会被误提交。
