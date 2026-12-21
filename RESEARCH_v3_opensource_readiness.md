# RESEARCH v3 — 开源合规与安全改造调研（MagnetSearch → 蛛丝马迹 / Traceweave）

> 调研日期：2026-12-21
> 调研对象：`I:/orcabot/magent/angelfish`（当前分支 `lilcandi/chore-onboard-project-status`）
> 目的：为即将以新名「蛛丝马迹 / Traceweave」在 GitHub 开源做合规与安全改造，给出可执行的整改清单。
> 说明：本报告中的「行号」均基于当前工作树文件；风险等级定义为 **高 / 中 / 低**。

---

## 0. 执行摘要

| 维度 | 结论 |
|---|---|
| 不应公开内容 | 发现 **17 类**风险项，其中高风险 5 类（作者邮箱随 git 历史公开、真实用户数据库/登录 Cookie 目录、内部调研文档中的本机代理与绝对路径、JS 挑战逆向/绕过 ToS 描述、`.gitignore` 覆盖缺口）。 |
| 合规声明 | README 现有「合规声明」仅 1 段（README.md:217-219），**远不足以覆盖** DHT 爬取、JS 挑战绕过、JavDB 成人内容、自动代理、无头浏览器、内置下载器等场景，需重写。 |
| 许可证 | 推荐 **AGPL-3.0**（次选 MIT，但需接受网络服务可闭源复用风险）；理由见 §3。 |
| 工程化 | LICENSE / CONTRIBUTING / CODE_OF_CONDUCT / SECURITY.md / .github CI / 锁文件 / 构建文档 **全部缺失**；版本号 0.1.0 建议升至 3.0.0（见 §4.6）。 |
| 安全隐私 | `proxy_detect.py` 静默读取系统代理+扫本地端口且无用户确认；`downloader.py` 全网卡监听+真实内容下载+启动自动续传，均无用户确认门。详见 §5。 |

---

## 1. 仓库现状审计：不应公开的内容清单

### 1.1 git 元数据（最高优先级——随每次提交公开）

| # | 位置 | 发现 | 风险 | 处理建议 |
|---|---|---|---|---|
| 1 | `.git/config` `user.email = leoocandi@qq.com`；全部历史提交作者（如 `53f5512`） | 个人 QQ 邮箱随 **每一个 commit** 公开，GitHub 上可被抓取、关联真实身份、被垃圾邮件/撞库利用 | **高** | 开源前用 `git filter-repo` 或 `git filter-branch` 重写历史作者邮箱为匿名/项目邮箱（如 `noreply@users.noreply.github.com` 或专用公开邮箱），并 `git config user.email` 改为同一值；注意重写历史后需强制推送且通知协作者。 |
| 2 | `.git/config` `user.name = lilcandi`；分支名 `lilcandi/chore-onboard-project-status` | 用户名公开（相对邮箱风险低，但会与邮箱一起形成身份关联） | 中 | 同上重写历史；分支名仅本地，推送前改为 `main`/`develop` 等功能名。 |

### 1.2 真实用户数据 / 运行时产物（当前在被忽略目录，但极易误提交）

| # | 位置 | 发现 | 风险 | 处理建议 |
|---|---|---|---|---|
| 3 | `data/magnet.db`（80KB，当前 0 行但为真实用户库；HANDOFF.md:597 记录曾有 779 条、HANDOFF.md:401 记录 351 行） | 真实搜索历史、收藏、下载任务、DHT infohash，可能含用户搜索的成人关键词 | **高** | 保持 `data/` 忽略；开源前删除本地 `data/` 整个目录或确认无敏感数据；README 明确「运行时数据仅存本地」。 |
| 4 | `data/browser_profile/`（Playwright 持久化会话目录，headless.py:78-82 创建；HANDOFF.md:322,326 记录含 `remember_me_token`、`cf_clearance`、`_jdb_session` 等 Cookie） | **JavDB 登录态 Cookie / 成人站会话**，一旦泄露等于账号被盗 | **高** | 删除本地 `data/browser_profile/`；`.gitignore` 追加根级 `browser_profile/`（当前仅 `data/` 覆盖，若用户改数据目录即暴露）。README/SECURITY 中说明该目录含凭证、勿分享。 |
| 5 | `data/zh2en.json`（39B，内容 `{"流浪地球": "The Wandering Earth"}`） | 用户翻译查询缓存，虽当前无害，但属真实用户搜索词 | 低 | 随 `data/` 忽略即可；README 说明缓存本地。 |
| 6 | `data/downloads/`、`data/meta_tmp/`、`data/thumbs/` | 下载文件/元数据临时文件/缩略图缓存 | 中 | 随 `data/` 忽略；README 说明。 |

### 1.3 文档中的本机路径、代理地址、内部侦查信息

| # | 位置 | 发现 | 风险 | 处理建议 |
|---|---|---|---|---|
| 7 | `HANDOFF.md:40,43` `C:\Users\candi\...\Python312\python.exe`；`:46` `I:\vibecoding\magent`；`:7` `K:` 盘迁移说明；`:570` `I:\vibecoding\magent\HANDOFF.md` | 开发者本机用户名 `candi`、多个本地盘符路径 | 中 | 用占位符 `<你的 Python 路径>`、`项目根目录` 替换；HANDOFF 属内部文档，建议**不随开源发布**或移到 `.github/` 之外并脱敏。 |
| 8 | `HANDOFF.md:56` 用户机器 Clash 端口 `127.0.0.1:7897`；`README.md:130` 代理示例 `http://127.0.0.1:7890`；`magent/config.py:37`、`magent/sources/base.py:37,55`、`magent/health.py:59`、`magent/ui/main_window.py:251`、`tests/test_proxy_detect.py:7-11`、`tests/test_proxy_fallback.py:56,68` 同类地址 | 本机代理端口 **暴露开发者翻墙工具配置习惯**（7890/7897/10808） | 中 | 这是「示例值」，可保留 1 处通用示例（如 `http://127.0.0.1:7890`），但**移除声称「本机实测」的措辞**（HANDOFF.md:56、test_proxy_detect.py:7）并改为中性描述；测试用 `:9`/`:1` 等保留端口即可。 |
| 9 | `RESEARCH_v2_revive_sources.md:5,17,18,20,26,62,203,211,216,220,225,285,292` | **详细记录本机系统代理 `127.0.0.1:10808`、注册表 `HKCU\...\Internet Settings` 的 `ProxyEnable/ProxyServer`、监听进程 `K:\v2rayN-windows-64\bin\xray\xray.exe`、`ProxyOverride` 内容、探测脚本清单** | **高** | 这是最典型的「内部说明只适合开发者」内容。建议：整份 `RESEARCH_v2_*`（12 篇）与 `HANDOFF.md`、`PROPOSAL_v2.md`、`TECH_DESIGN.md`、`V2_*_CHANGELOG.md` **不纳入开源发布**，或统一移入私有仓库；若必须保留，逐条脱敏为「某本地代理端口」「某 v2rayN 类客户端」。 |
| 10 | `RESEARCH_v2_revive_sources.md:293` `C:\Users\candi\AppData\Roaming\orca\chat-scratch\7c3a...\source_probe\` | 开发者 Agent 会话临时目录绝对路径（含会话 ID），暴露内部工作流 | 中 | 删除该行或脱敏。 |
| 11 | `V2_BATCH1_CHANGELOG.md:31`、`V2_DOWNLOADER_CHANGELOG.md:128,136`、`build_headless_addon.py:10` | `C:\Users\candi\...\python.exe` 个人路径 | 中 | 改为 `python` / `python3`；`build_headless_addon.py:10` 是文档字符串示例，改通用写法。 |
| 12 | `HANDOFF.md:541,597` 应用图标来源 `L:\lolita.png`、用户库 779/351 条；`:143,150` CF turnstile 对抗记录；`:322-326` Cookie 名与验证方法 | 真实用户数据规模、成人站登录排查细节 | 中 | 随 HANDOFF 脱敏或不上线。 |
| 13 | `magent/proxy_detect.py:3` 模块注释「本机 Windows 系统代理为 127.0.0.1:10808（v2rayN/xray）」；`:41` 示例；`:15` 候选端口表 | 源码内嵌真实本机代理情报 | 中 | 注释改为中性说明（如「常见本地代理端口」）；候选端口表本身是功能需要可保留，但去掉「v2rayN/xray」字样。 |
| 14 | `tests/test_proxy_detect.py:7` 文档字符串「本机实测：Windows 系统代理 127.0.0.1:10808 应被探测到」；`tests/test_krpc.py:25` `10.0.0.1` 测试 IP | 测试内真实环境描述 | 低 | 改测例注释为通用描述；`10.0.0.1` 是文档保留地址，可保留。 |

### 1.4 `.gitignore` 覆盖缺口（导致敏感产物可能被误提交）

| # | 位置 | 发现 | 风险 | 处理建议 |
|---|---|---|---|---|
| 15 | `.gitignore:1` 仅 `data/`，无根级 `browser_profile/`、`*.db`、`*.json`、`headless_addon/`、`thumbs/`、`meta_tmp/`、`downloads/`、`*.zip` | 若用户改数据目录、或从其他目录运行，真实 DB/登录 Cookie/下载文件/*.db 会被 git 追踪；`MagnetSearch-headless-addon.zip`（43MB）本地存在（虽当前 dist/ 已忽略） | 中 | 追加：`browser_profile/`、`*.db`、`config.json`、`stats.json`、`zh2en.json`、`headless_addon/`、`*.zip`、`coverage.xml`、`.coverage`、`.venv/`、`venv/`、`*.met`（如为生成物）。注意 `data/` 已覆盖子目录，此处补的是「数据目录外」的兜底。 |

### 1.5 已确认无硬编码密钥 / 邮箱

- 全仓扫描（排除 build/dist/.git）**未发现** API Key / Token / Bearer / password / 个人邮箱硬编码（见 §0 方法说明中 grep 结果）。`magnet.pics`、`MyMemory`、`TVMaze`、`emule-security.org server.met` 均为公共无 Key 接口。
- 唯一外泄身份渠道是 **git 提交作者邮箱（#1）** 与文档中的本机信息（#7-#14）。

---

## 2. 合规风险审查 + README 声明草案

### 2.1 必须披露的风险点（逐条对应代码）

| 风险域 | 具体功能 / 代码依据 | 开源项目必须声明的要点 |
|---|---|---|
| 版权 / 盗版 | DHT 爬虫（README.md:10-11）、12 个磁力搜索源（README.md:96-110）、内置下载器（magent/downloader.py:167-203）、ed2k 转交（README.md:15） | 工具中立性：仅提供检索与传输能力，**不托管、不上传、不推荐任何侵权内容**；用户须只对有合法授权的资源使用；不提供「避税/规避版权」指引。 |
| 成人内容 | JavDB 番号搜索（README.md:143-148；magent/javdb.py）、MissAV 跳转（HANDOFF.md:291-296） | 明确标注「含成人站点检索，仅供合法年龄用户、遵守当地法规」，建议 README 顶部加 NSFW 提示；不得在宣传物料中展示露骨内容。 |
| 站点 ToS / 反爬 | 黑马磁力自建 JS 挑战逆向通关（README.md:102,123；magent/sources/heimabo.py:1-16）；BTSOW JS 门禁 + Playwright 绕过（README.md:175-182）；Cloudflare turnstile 对抗记录（HANDOFF.md:143,150）；伪装 UA（magent/headless.py:190-192） | 声明「对目标站点的访问须遵守其 robots.txt / ToS；本项目不鼓励绕过访问控制；反爬适配仅为兼容公开接口，使用者自负法律责任」；建议默认限速（已有 out_pps 150、单源超时 22s、熔断 5 分钟，README.md:116-118）并文档化为「爬虫礼仪」。 |
| 爬虫礼仪 | DHT 主动爬取 150 pps（README.md:10）、元数据 BEP-9 并发 24（config.py:28）、myMemory 翻译桥（magent/zh2en.py:1-4）、whatslink 截图 API（README.md:168） | 声明「合理限速、尊重站点负载、不批量灌水；第三方 API 遵守其使用条款」。 |
| 隐私 | 本地 SQLite 存储（README.md:6）、搜索历史/收藏（README.md:14）、浏览器登录 Cookie（headless.py:78-82,352-375）、自动代理探测（proxy_detect.py）、内置下载器 0.0.0.0 监听（downloader.py:78） | 声明「无遥测/无账号/无第三方上传（README.md:6 已声明）」；补充「搜索词、历史、登录态仅存本机；自动代理探测只在本机进行；请妥善保管 browser_profile 目录」。 |
| 滥用防范 | 内置下载器无成人内容过滤、无版权校验 | 声明「禁止用于传播违法内容、恶意刷量、DDoS；开发者不对用户行为负责」。 |
| 未成年人 | JavDB / MissAV 入口 | 声明「18+，未成年人禁止使用成人检索功能」。 |

### 2.2 README 合规声明草案（替换 README.md:217-219 现有单段）

> 以下文本可直接粘贴为新的 `## 合规与免责声明` 章节，并建议在 README 顶部加一行 `> ⚠️ 本工具包含成人站点检索能力，仅限成年人使用。`

```markdown
## 合规与免责声明

蛛丝马迹 / Traceweave（原 MagnetSearch）是一个**本地运行、无账号、无遥测**的
互联网信息检索工具。请在使用前仔细阅读以下条款，使用即表示你已理解并同意：

### 1. 合法使用
- 本工具仅提供磁力链接 / eD2K 链接的**检索**与由你主动发起的**下载**能力，
  本身不托管、不上传、不存储任何内容文件，也不推荐任何特定资源。
- 请**仅对你拥有版权或获得合法授权的内容**使用下载功能。未经授权下载、
  传播受版权保护的内容可能违反你所在地区的法律，由此产生的一切责任由使用者自行承担。
- 本工具**不适用于**任何违法用途；开发者不支持、不鼓励任何侵犯知识产权、
  传播违法信息或规避法律的行为。

### 2. 成人内容
- 本项目提供对 JavDB 等成人站点的检索入口，并链接到第三方成人网站。
  该功能**仅限年满 18 周岁（或当地法定成年年龄）的用户**在法律允许的地区使用。
  未成年人请勿使用相关功能；开发者不对第三方站点的内容承担任何责任。

### 3. 第三方站点与 ToS
- 本工具通过公开接口 / RSS / 页面解析访问多个第三方站点。这些站点可能随时
  变更、限制或禁止自动化访问。使用者应**遵守目标站点的服务条款与 robots.txt**。
- 项目中包含少量为兼容站点访问控制而做的协议适配（如某些站点的 JS 挑战
  自动通关）。这些实现仅用于研究与技术兼容，**不承诺持续可用，也不构成对
  绕过任何站点安全机制的建议或授权**。请勿将其用于未经授权的批量抓取、
  规避付费墙或攻击性用途。

### 4. 爬虫礼仪
- 默认启用发包限速（150 包/秒）、单源超时与失败熔断，以降低对网络与站点的影响。
  请勿擅自提高并发或关闭限速进行大规模抓取；请尊重目标站点与公共 DHT 网络的负载。

### 5. 隐私与数据
- 搜索历史、收藏、索引数据库、缩略图缓存与浏览器登录会话（browser_profile）
  **仅保存在你的本机**，不会上传给开发者或任何第三方服务器。
- 自动代理探测仅读取本机系统代理设置 / 探测本地端口，**不上传任何数据**。
- 请勿将包含个人数据的 `data/`（或打包版 `%LOCALAPPDATA%\\magent`）目录分享给他人，
  其中可能包含你的搜索记录与站点登录 Cookie。

### 6. 免责
- 本软件按「现状」提供，不附带任何明示或暗示的担保。因使用本软件导致的
  法律风险、账号封禁、设备损坏或数据丢失，开发者不承担任何责任。
```

> 补充建议：把现有 README.md:6「无遥测、无账号、无第三方 API」中的「无第三方 API」改为更准确的
> 「不依赖需要鉴权的私有 API；部分功能调用公开第三方服务（MyMemory/TVMaze/whatslink）」，避免误导。

---

## 3. 许可证选择

### 3.1 四者对比（针对「个人开发者 / 宽松使用保留署名 / 可能商业化 / 含网络爬虫」）

| 许可证 | 宽松度 | 署名要求 | 商业化 | 网络使用 / 爬虫场景 | 主要风险 |
|---|---|---|---|---|---|
| **MIT** | 最宽松 | 保留版权声明即可 | 允许闭源商用 | 对 SaaS / 网络服务**无任何约束**——他人可把本项目改造成闭源在线服务，无需开源改动 | 爬虫/聚合能力可被商业服务白嫖；无法强制回馈 |
| **Apache-2.0** | 宽松 | 保留声明 + NOTICE；含**明确专利授权** | 允许闭源商用 | 同样不管网络服务；专利条款对防御性专利诉讼有用 | 需要维护 NOTICE / 变更说明，合规略繁琐；对本项目无专利池的现状收益有限 |
| **GPL-3.0** | 强 copyleft | 衍生作品须同许可证开源 | 可商用但必须开源衍生代码 | **漏洞**：通过 HTTP/网络提供服务不构成「分发」，SaaS 可闭源使用（AGPL 正是为堵此洞） | 对桌面项目合适，但挡不住「云端爬虫服务」闭源复用 |
| **AGPL-3.0** | 最强 copyleft | 衍生 + **网络服务用户均须开源** | 可商用但任何修改（含 SaaS）须公开源码 | **最适合网络爬虫/聚合类项目**：别人拿去在线提供服务也必须开源改动 | 商业客户可能因「网络触发开源」却步；与「希望宽松」的诉求有张力 |

### 3.2 推荐

- **首选 AGPL-3.0**：本项目的核心价值是爬虫/聚合与搜索管线，最可能被复用的方式是「改成在线服务」。AGPL-3.0 第 13 条可确保任何网络服务形式的修改都回馈社区，符合「含网络爬虫」的诉求。保留署名由许可证自动满足。
- **次选 MIT**：若开发者把「宽松使用、吸引商业采用」置于「防止闭源 Service 白嫖」之上，则选 MIT——但需明确接受「任何人可闭源商用/做 SaaS」的后果。
- **不建议 GPL-3.0**（对网络服务形同虚设，却被误以为有保护）与 **Apache-2.0**（专利条款收益与维护成本不匹配当前项目规模）。
- 落地：在根目录放完整 `LICENSE`（AGPL-3.0 全文），`pyproject.toml` 增 `license = {text = "AGPL-3.0-only"}` 与 `classifiers`，README 顶部加许可证徽章/段落。**注意**：现有依赖 `libtorrent`（BSD-2）、`PySide6-Essentials`（LGPL-3 / GPL-3 商业许可）、`curl_cffi`（BSD）与 AGPL 兼容，但 PySide6 分发需遵守其 LGPL/GPL 义务（动态链接 + 提供源码/许可文本），打包发布时须在发行包内附第三方许可清单。

---

## 4. 开源前必做清单（按优先级）

### P0 — 发布前必须完成

1. **LICENSE 文件**：根目录新增 `LICENSE`，写入选定许可证全文（§3 推荐 AGPL-3.0）；`pyproject.toml` 补 `license`/`classifiers` 字段。
2. **身份与历史脱敏**：按 §1 #1/#2 重写 git 提交作者邮箱/用户名；改本地 `git config`。
3. **删除内部文档与真实数据**：`HANDOFF.md`、12 篇 `RESEARCH_v2_*.md`、`PROPOSAL_v2.md`、`TECH_DESIGN.md`、`V2_*_CHANGELOG.md` 为内部研发记录，**建议移出公开仓库**（或统一脱敏）；删除 `data/`、`dist/`、`build/` 本地产物（当前均已被 .gitignore 覆盖，但发布前确认 `git status` 干净）。
4. **README 重写**：按新品牌「蛛丝马迹 / Traceweave」重写标题与介绍（当前 README.md:1 仍为 MagnetSearch），替换合规声明为 §2.2 草案；修正 README.md:6「无第三方 API」措辞；移除/脱敏本机代理实测描述（README.md:112,130）。
5. **`.gitignore` 补充**：见 §1 #15，追加 `browser_profile/`、`*.db`、`config.json`、`stats.json`、`zh2en.json`、`headless_addon/`、`*.zip`、`coverage.xml`、`.coverage`、`.venv/`、`venv/`。
6. **SECURITY.md**：新增，披露报告渠道（GitHub Security Advisories 或邮箱）、支持的版本、以及「浏览器登录会话/下载目录属本地敏感数据」的提示。

### P1 — 发布同期

7. **CONTRIBUTING.md**：贡献流程、开发环境（Python 3.10–3.12，见 pyproject.toml:10）、`pytest` 命令、源码适配器新增方式（README.md:192）。
8. **CODE_OF_CONDUCT.md**：采用 Contributor Covenant 2.1。
9. **CI（GitHub Actions）**：新增 `.github/workflows/ci.yml`，在 push/PR 上跑 `python -m pip install -r requirements-dev.txt -r requirements.txt && python -m pytest tests/ -q`（当前 177 个测试，纯离线，见 HANDOFF.md:740）。建议矩阵 Python 3.10–3.12；`libtorrent`/`PySide6` 在 CI 无 GUI 环境下可只跑不依赖 Qt 显示的测试（需验证 `QT_QPA_PLATFORM=offscreen`）。
10. **依赖锁文件**：当前无 `requirements.txt` 版本上限（只有 `>=`），也无锁文件。建议 `pip-compile` 生成 `requirements.lock.txt`（含 dev/headless 分组）并在 CI 用 `pip install -r requirements.lock.txt` 保证可复现；或用 `uv.lock`/`poetry.lock`。
11. **构建文档**：把 README.md:196-215 的 PyInstaller 说明抽到 `docs/BUILDING.md`，补充「第三方许可清单」与「代码签名」章节（当前 README.md:215 承认未签名、Defender 误报）。

### P2 — 发布后迭代

12. **GitHub 仓库配置**：topics 建议 `python`, `desktop-app`, `pyside6`, `dht`, `bitTorrent`, `magnet-link`, `search-engine`, `web-scraping`, `ed2k`, `libtorrent`, `windows`；Description 用「本地优先的多维度互联网信息挖掘工具（DHT / 磁力 / ed2k 检索）」；启用 Issues / Discussions、分支保护、Dependabot。
13. **版本号管理**：见 §4.6。
14. **代码签名 / 安装包**：SignPath 对开源免费（HANDOFF.md:22 已调研）；Inno Setup 安装包为 M3 遗留待办（HANDOFF.md:677）。
15. **THIRD_PARTY_NOTICES.md**：列出 libtorrent / PySide6 / curl_cffi / Playwright 等许可证与来源，满足分发合规。

### 4.6 版本号：0.1.0 要不要升到 3.0.0？

- 现状：`pyproject.toml:7` `version = "0.1.0"`，但功能已远不止原型（DHT 持久化 + BEP-51、12 源聚合、内置下载器、v2.0 架构优化、无头组件包）。README.md:177/198 与 HANDOFF.md:693 已自称「v2.0」，版本与文档严重脱节。
- 建议：**升到 3.0.0**，理由：
  1. 开源首发是产品定位的断点（改名「蛛丝马迹 / Traceweave」+ 内置下载器 + 架构升级），主版本跃迁能清晰 signalling；
  2. 避免「0.x」给人的「不稳定/不可用」暗示，利于分发；
  3. 与已有「v2.0」内部称谓对齐并超越——以 `3.0.0` 作为首个公开版本，文档统一为 Traceweave 3.x。
- 落地：`pyproject.toml:7` 改 `3.0.0`；`magent/downloader.py:83` 的 `user_agent = "magent/0.1"` 改为 `traceweave/3.0`（或读 `importlib.metadata.version`）；README 版本徽章、CHANGELOG 首条对齐；打包产物名由 `MagnetSearch*` 改为 `Traceweave*`（spec 文件与 README.md:196-215 同步）。
- 若团队希望保留 SemVer 严谨性，也可升 `2.0.0`（与文档 v2.0 一致），但**不建议继续用 0.1.0**。

---

## 5. 安全隐私专项审查

### 5.1 自动代理探测（`magent/proxy_detect.py`）

**做了什么（代码依据）**
- `detect_proxy()`（:83-95）按「系统代理 → 环境变量 → 本地端口」顺序探测：
  - `_windows_system_proxy()`（:26-59）读 `HKCU\...\Internet Settings` 的 `ProxyEnable`/`ProxyServer`（经 `winreg`）。
  - `_env_proxy()`（:62-73）读 `HTTPS_PROXY/HTTP_PROXY/ALL_PROXY` 等环境变量。
  - `_scan_local_ports()`（:76-80）对 8 个常见端口（:15）做 `socket.create_connection(timeout=0.25)`。
- 只做本机 TCP 连通探测，不访问外部、不上传数据（:86 注释与实现一致）。**这是正面事实，应公开披露以建立信任。**

**风险与缺口**
| 风险 | 依据 | 等级 | 建议 |
|---|---|---|---|
| **无用户确认、静默启用**：主窗口初始化即调用（main_window.py:371-377），探测结果自动注入 `need_proxy` 源（main_window.py:783-784,1100-1101；sources/__init__.py:49），用户不知情 | 源码 | **中**（隐私透明度） | 增加**首次启动的用户确认/开关**：设置里「自动探测本机代理」默认开启但首次弹一次说明（说明只读本机设置/端口、不上传），可一键关闭；README/SECURITY 明确披露。 |
| 环境变量代理被自动采用：企业/公共机器上 `HTTP_PROXY` 可能是监控/审计代理，用户无感知地把搜索流量（含成人关键词）经其转发 | :62-73 | 中 | 同上确认机制；UI 显示「已采用自动探测到的代理地址」（可打码）并允许一键清除。 |
| 端口扫描被本地安全软件误报为入侵行为 | :76-80 | 低 | README 说明「仅连 127.0.0.1 常见端口、无外部连接」；考虑把扫描端口表做成可配置。 |
| 探测结果写入全局 `sources.RUNTIME["auto_proxy"]` 内存态，其他模块可读；不落盘（正确） | main_window.py:376 | 低 | 保持不落盘；诊断导出时注意脱敏（RESEARCH_v2_observability_packaging.md:233-240 已提出 `_redact_proxy`，建议采纳）。 |

**结论**：功能本身隐私风险低（本机、无上传），真正缺口是**透明度与用户控制**。建议以「首次确认 + 可关闭 + 状态可见 + 文档披露」四件套解决，无需改动探测逻辑。

### 5.2 内置下载器（`magent/downloader.py`）

**做了什么（代码依据）**
- `add_task()`（:167-185）把 infohash 转成 magnet URI 并 `add_torrent` 真实下载内容到 `save_path`（默认 `data/downloads`，config.py:21），**不使用 `upload_mode`**（:191 注释）。
- session 设置（:69-96）：`listen_interfaces = "0.0.0.0:0"`（:78，监听所有网卡的随机端口）、加入 3 个公共 DHT bootstrap（:39-43）、`user_agent = "magent/0.1"`（:83）。
- `seed_after_done` 默认 False（config.py:42）；为 True 时下载完成不 pause（:322-328），会继续上传做种。
- `_resume_pending()`（:147-163）启动时自动把上次未完成的任务重新加回 session（续传）。
- `remove(delete_files=True)`（:224-245）可删除已下载文件，UI 有二次确认（download_dialog.py:152-156）——**这是已有正面控制**。

**风险与缺口**
| 风险 | 依据 | 等级 | 建议 |
|---|---|---|---|
| **「一键下载真实内容」无版权/内容确认**：主窗口「用内置下载器下载」（main_window.py:1409-1431）点一下即下载，无成人内容提示、无合法性确认 | 源码 | **中**（合规 + 误操作） | 首次使用内置下载器弹一次「仅下载你有权获取的内容 / 成人内容风险」确认；设置里可关闭该提示。 |
| **0.0.0.0 全网卡监听 + DHT**：下载 session 在所有网卡监听并连公共 DHT（:78,39-43），暴露本机端口与下载行为；防火墙/局域网可见 | 源码 | 中 | 披露于 SECURITY/README；提供「限制监听地址/仅 IPv4」或关闭 DHT 的高级选项；说明与 metadata.py 一样使用独立 session。 |
| **启动自动续传**：重启后自动恢复未完成下载（:147-163），可能下载用户已遗忘的内容，占用带宽/磁盘 | 源码 | 低-中 | 提供「启动时是否自动续传」开关；文档披露。 |
| **做种上传**：`seed_after_done=True` 时向全网上传（:322-328） | 源码 | 中（隐私/带宽） | UI 明确标注该选项含义（会上传），默认保持 False；README 披露。 |
| **download_dir 任意路径**：用户可配任意保存目录（main_window.py:321-332），配合 delete_files 有误删风险 | 源码 | 低 | 已有删除二次确认；建议限制不要在程序目录/系统目录下载并提示。 |
| **user_agent 版本号过期**：`magent/0.1`（:83）与 §4.6 的 3.0.0 不一致 | 源码 | 低 | 改为动态版本或 `traceweave/3.0`。 |

**结论**：下载器风险集中在「用户不知情」而非代码漏洞。建议新增**三类确认门**：①首次下载的合法性提示；②做种开启提示；③自动续传开关。并在 SECURITY.md 披露 0.0.0.0 监听与 DHT 行为。

### 5.3 其他需公开披露的安全事实（汇总）

- 无头浏览器用持久化 profile 保存成人站登录 Cookie（headless.py:78-82,352-375）——**勿分享 `data/browser_profile`**，应在 SECURITY.md 明说。
- `search_history` / `favorite` 本地库（README.md:14）——隐私披露。
- 伪装 UA + JS 挑战通关（headless.py:190-192；heimabo.py:1-16）——合规披露（已在 §2 覆盖）。
- URL/路径拼接：`thumbs.py`/`javdb.py` 用 `urllib.parse.quote`（HANDOFF.md:165 记录修复），未发现明显注入点。

---

## 6. 附：本次调研方法与覆盖说明

- **读取文件**：README.md、HANDOFF.md、pyproject.toml、requirements.txt / requirements-dev.txt、.gitignore、两份 `.spec`、`magent/` 全量模块（重点 `proxy_detect.py`、`downloader.py`、`headless.py`、`config.py`、`sources/base.py`、`sources/heimabo.py`、`zh2en.py`）、`tests/` 抽样、12 篇 RESEARCH_v2_*.md 及 CHANGELOG。
- **扫描手段**：`git ls-files` 与全盘 `find` 对比；grep 检索个人路径 / 代理地址 / 邮箱 / Token/Key/password / Cookie 名；`git check-ignore` 验证忽略规则；`git config`/`git log` 检查作者身份；用系统 Python 3.12 读取本地 `data/magnet.db` 表结构。
- **未发现**：硬编码 API Key/Token/密码、明文个人邮箱（除 git 作者元数据）、遥测上报代码。
- **限制**：本报告基于静态审计与本地数据抽样，未对运行中的网络流量做抓包验证；git 历史重写会改变所有 commit SHA，执行前需备份并协调协作者。

---

**报告结论一句话**：技术代码本身没有致命后门，但「身份元数据 + 内部侦查文档 + 真实数据目录 + 不完整的 .gitignore」构成开源泄露面；合规声明与用户确认机制是发布前必须补齐的两块短板；许可证建议 AGPL-3.0，版本号建议升至 3.0.0 并以 Traceweave 品牌统一。
