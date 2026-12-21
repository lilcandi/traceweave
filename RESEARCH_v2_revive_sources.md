# MagnetSearch v2 不可达源复活调研（2026-12-21）

> 调研对象：`magent/sources/__init__.py` 的 `SOURCES` 列表与 `RESEARCH_v2_more_sources.md` 失败清单中的 9 个源：nyaa、dmhy、bitsearch、solid、knaben、yts、btsow、btmovi、heimacili。
>
> 调研方法：阅读 `magent/sources/base.py`、`magent/health.py`、`magent/headless.py`、`magent/javdb.py`、`magent/config.py`、`magent/ui/main_window.py` 与各源适配器；在本机按 **DNS → TCP → TLS → HTTP** 四层实测，逐站对比 `urllib`（项目当前 HTTP 层）与 `curl_cffi 0.16.3` Chrome 指纹（项目已有依赖），对需要代理的站使用本机实测发现的 Windows 系统代理 `http://127.0.0.1:10808` 复测，对 JS 壳页用 Playwright Chromium 实际渲染。
>
> 证据标签：**【实测】**=本次在本机拿到明确分层结果；**【代码】**=从项目代码可直接确认；**【推测】**=合理但从本机无法证实。所有"可用"结论均以拿到真实 infohash / 结构化结果为准，不把 HTTP 200、challenge token 或空壳页算作可用。

---

## 0. 结论摘要（先看这里）

### 0.1 用户的 9 个红点里，只有一个是"运气不好"——本机已经有可用代理，只是应用没用它

**【实测】** 调研当天本机 Windows 系统代理设置为：

- `HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings`：`ProxyEnable=1`、`ProxyServer=127.0.0.1:10808`
- `127.0.0.1:10808` 正在监听，进程为 `K:\v2rayN-windows-64\bin\xray\xray.exe`
- 用户反馈里说的"7897 通常未监听"属实，但**当前实际运行的是 v2rayN/xray，端口 10808**
- `ProxyOverride` 为 `<local>;localhost;127.*;10.*;172.16.*;...;192.168.*`，即本地地址绕过、外网走代理

**【代码】** 但 `magent/config.py` 的 `DEFAULTS["proxy"] = ""`；`magent/sources/base.py` 的 `_opener_for("")` 使用 `ProxyHandler({})` **显式屏蔽系统代理**。所以用户虽然没有在 MagnetSearch 设置里填代理，机器上其实一直有可用代理，应用却始终直连，于是 `nyaa/dmhy/bitsearch/solid` 等站全红。这是当前"不可用源"的最大单一原因，且是**纯配置/自动发现问题，不需要改任何站点解析**。

**【实测】** 通过上述代理后的结果：

| 源 | 直连 | 走 `127.0.0.1:10808` | 结论 |
|---|---|---|---|
| nyaa.si | TCP 超时 | HTTP 200，75 个 infohash（1.8s） | **代理可直接救活** |
| dmhy | TCP 超时 | HTTP 200，2.4MB RSS，含 `<item>` + `magnet:?xt` | **代理可直接救活** |
| bitsearch.eu/.to | TCP 超时 | HTTP 200，20 个 hash（2–7s） | **代理可直接救活** |
| solidtorrents.to | TCP 超时 | HTTP 200，20 个 hash（3.6s） | **代理可直接救活** |
| yts.mx | TCP 超时 | TLS EOF | 旧域坏；**换 API 新域可救** |
| knaben | TCP/TLS 通，但 API 404 | 仍 404 | **接口改版，代理救不了** |
| btsow（当前 .live） | TCP 超时 | 200 但门户壳页 | 需换 `.garden` 新域 |
| heimacili | 200 但 CF 挑战 | 200 但 CF 挑战 | **不建议救** |
| btmovi | 读超时/403 | 403 | **不建议救** |

### 0.2 九个源按"值不值得救"分三类

- **值得救，投入产出比最高（P0）**：`nyaa`、`dmhy`、`bitsearch`、`solid` —— 只要让应用自动发现并使用本机系统代理，四个源立刻从红变绿；其中 `bitsearch` 是唯一支持深翻页的通用源。
- **值得救，但要改端点（P1）**：`yts`（换 `movies-api.accel.li/api/v2`）、`btsow`（换 `btsow.garden` 且需无头渲染/代理）。两者本次都实测拿到了真实结果。
- **不建议救（P2）**：`knaben`（API 已 404 `Invalid path`，无新端点）、`heimacili`（Cloudflare Turnstile，`headless.py` 实测停在 `Just a moment`）、`btmovi`（首页 200 但搜索页 403，无头同样 403）。

### 0.3 关于截图里的红点：部分是"健康检查误判"，部分是"真红"

**【代码】** `magent/health.py::check_source()` 对未配置代理的源只做一次 `probe(timeout=5)`，超时即 `STATE_FAIL`（红），不会区分"需代理但没配"（黄）；`magent/ui/main_window.py` 的 `_health_task` 对 `probe_url` 指向 **API 端点**的源（solid 等）不给慢源超时，统一 5 秒。而 `base.SearchSource.probe()` 只要 HTTP 200 且含 marker 就判"可用"，**并不验证能否解析出 infohash**——所以 `heimacili` 首页 200 会被判绿，但实际搜索页是 403/CF 挑战。这解释了"大量红点"里既有真不通，也有判定口径过粗的问题。

---

## 1. 逐源诊断与复活方案

### 1.1 Nyaa（nyaa.si / nyaa.net）

**不可用的具体原因【实测】**：

- `nyaa.si` DNS 正常（返回 `199.59.148.106` 等 FB/Cloudflare 系 IP），但 **TCP 443 握手 12s 超时**，TLS/HTTP 根本没开始——不是 DNS 污染（域名解析正确），不是 TLS 指纹问题。
- `nyaa.net` 直连 TCP/TLS 通，HTTP 200 RSS，但**不稳定**：首轮 5.3s 拿到 74KB RSS，第二轮同样请求 10s 超时；`curl_cffi` 反而两次都超时（说明与浏览器指纹无关，是链路抖动）。
- **【代码】** `nyaa.py` 目前只请求 `nyaa.si`，`need_proxy=True`。

**有没有办法变可用（成本从低到高）**：

1. **【实测可行，最低成本】启用本机系统代理**：走 `127.0.0.1:10808` 后 `nyaa.si` 1.8s 返回 75 个 infohash，直接可用。配合第 3 节自动代理探测，用户零配置即可恢复。
2. **【实测可行，小改动】把 `nyaa.net` 加入 `race_mirrors`**：`nyaa.net` 无需代理偶发可用、RSS 与 `.si` 同构（`<nyaa:infoHash>` 可直接复用现有解析器）；它适合作为"无代理时的尽力而为"补充，但不能替代代理路径，因为 3 次里 2 次超时。建议 `MIRRORS=("https://nyaa.si","https://nyaa.net")`，并让 `probe_url` 双探测。
3. **【实测无效】`curl_cffi` Chrome 指纹**：对 `.si` 和 `.net` 均超时，救不了。
4. **Playwright**：不需要；RSS 是静态 XML。

**结论**：**值得救**，优先级 P0，靠"自动代理 + 镜像竞速"即可。

### 1.2 DMHY（share.dmhy.org）

**不可用的具体原因【实测】**：DNS 正常（`104.244.43.229`），TCP 443 握手 12s 超时；`curl_cffi` 同样超时。不是 JS 挑战、不是指纹问题，是路由层到不了。

**有没有办法变可用**：

1. **【实测可行，最低成本】代理**：走 `10808` 后 HTTP 200，RSS 2.42MB，含 `<item>` 和 `magnet:?xt=urn:btih:`，现有 `dmhy.py` 解析器可直接用。
2. **【实测可行，零代理替代】AnimeGarden**：`api.animes.garden` 直连 3.9s 可用，已作为新源接入 `SOURCES`；其 `provider=dmhy` 的数据正好补上 DMHY 的中文动漫能力（见 `RESEARCH_v2_more_sources.md`）。这不算"救活 dmhy"，但能救活"中文动漫搜索"这个用户需求。
3. **【实测无效】`curl_cffi`**：超时，无改善。

**结论**：**值得救**，P0，代理即可；无代理用户由 AnimeGarden 兜底。

### 1.3 Bitsearch（bitsearch.eu / bitsearch.to）

**不可用的具体原因【实测】**：两个域 DNS 都返回正确 IP（`.eu` 为 `108.160.166.142`，`.to` 为 `199.59.149.230`），但 TCP 443 均 12s 超时；`curl_cffi` 也超时。不是接口改版（代码里的 `/search?q=` 页面在代理下结构未变），也不是 200 空壳。

**有没有办法变可用**：

1. **【实测可行】代理**：`.eu` 2.1s、`.to` 6.9s 均返回 HTTP 200 且含 20 个真实 infohash，现有 `parse_cards` 可用。它是唯一支持 `&page=N` 深翻页（`more_rounds=10`）的通用源，救活它对"继续搜索"价值最大。
2. **【实测无效】`curl_cffi`**：双域均超时。
3. **降低频率/换 UA**：无效，问题在 TCP 层，不是 WAF。

**结论**：**非常值得救**，P0 里优先级最高（深翻页价值）。

### 1.4 SolidTorrents（solidtorrents.to / .net）

**不可用的具体原因【实测】**：DNS 正常，TCP 443 双域均 12s 超时；`curl_cffi` 同样超时。`.cc` 猜测域 DNS 直接不存在（`getaddrinfo failed`），不是可用新域。

**有没有办法变可用**：

1. **【实测可行】代理**：走 `10808` 后 `solidtorrents.to` 3.6s HTTP 200，JSON 里 20 条真实结果，`solid.py` 的 `parse_rows` 可直接用。
2. **【实测可行，平替】Torrents-CSV**：`torrents-csv.com/service/search` 直连 0.6–2.9s 可用（`RESEARCH_v2_more_sources.md` 已验证并接入），同为通用 DHT 索引，能替代 solid 的"通用源"位置。
3. **【实测无效】`curl_cffi`**：超时。

**结论**：**值得救但可替代**，P0/P1 之间；代理路径保留，无代理时用户靠 Torrents-CSV。

### 1.5 YTS（yts.mx / yts.lt / yts.bz）

**不可用的具体原因【实测】**：这一条最具体——**不是被墙，是官方 API 域名迁移**。

- `yts.mx` DNS 正常但 TCP 超时；`curl_cffi` 也超时（旧域在本机彻底不可达）。
- `yts.lt` / `yts.bz` 直连 TCP/TLS 通、HTTP 200，但响应体只有 3011/418 字节、`movie_count=0`，并明确带有公告：
  > `NOTICE: Base URL moving to https://movies-api.accel.li/api/v2/`，`@meta.migration.new_base = https://movies-api.accel.li/api/v2/`
- 也就是说当前 `yts.py` 的三个 `_MIRRORS` 全部是失效/迁移前端点；即使某些请求 200，也拿不到电影 torrents，表现与"不通"一样。

**有没有办法变可用**：

1. **【实测可行，小改动】换 API 新域**：`https://movies-api.accel.li/api/v2/list_movies.json?query_term=one+piece&limit=5` 直连 1.9s HTTP 200，返回 `movie_count=16`、9 个 40 位 infohash；代理下同样 200（14KB）。把 `_MIRRORS` 改成 `("https://movies-api.accel.li", "https://yts.lt", "https://yts.bz")`，`yts.mx` 降为最后兜底即可，**不需要 curl_cffi**。
2. **【实测可行】代理 + 新域**：双保险，代理下新域也通。
3. **【实测无效】`curl_cffi` 救老域**：`yts.mx` 仍超时；`yts.lt/.bz` 用不用 cffi 都只有迁移公告。

**结论**：**非常值得救**，P1 且改动极小（换一个 URL 常量），是"投入产出比最高"的单点修复之一。

### 1.6 Knaben（api.knaben.eu / knaben.org）

**不可用的具体原因【实测】**：**接口改版/下线，代理救不了**。

- `api.knaben.eu` DNS、TCP（327ms）、TLS（610ms）**全部正常**，能拿到 HTTP 层响应；
- 但 `POST /api/v1/search` 与 GET 均返回 **HTTP 404**，body 为：
  ```json
  {"status":404,"error":{"type":"middleware_exception","reason":"Invalid path","caused_by":{"type":"invalid_path","reason":"Invalid path"}}}
  ```
- 走 `10808` 代理（HTTP 与 SOCKS 均试）依旧 404；
- `knaben.org` 根路径对 urllib 返回 403 `error code: 1010`（Cloudflare 拒绝该客户端），`api.knaben.eu` 试过 `/docs`、`/openapi.json`、`/v1`、`/v1/search` 等路径均为 403/404。
- **`curl_cffi` Chrome 指纹也无效**：POST 仍 10s 超时（直连）/ 404（带代理）。

**有没有办法变可用**：

1. **【实测】代理无效**：404 是服务端路径不存在，不是网络层问题。
2. **【实测】curl_cffi / 换 UA 无效**：1010 是 Cloudflare 对请求特征的封禁，但即使拿到 200 也没有有效搜索端点。
3. **【未找到】新端点**：本次没有查到 2026 年仍在维护的 Knaben API（网络资料称"最稳"是过时信息，见 `RESEARCH_v2_more_sources.md`）。**不编造新域**。
4. **降低频率**：无意义，404 与频率无关。

**结论**：**不建议救**。应从默认列表移除或默认关闭，避免长期红点；保留适配器代码但标 `enabled_by_default=False`。

### 1.7 BTSOW（btsow.live / .com / .icu / .garden）

**不可用的具体原因【实测】**：**域名轮换过期 + 入口是 JS 壳页**，且当前 `btsow.py` 的门户解析逻辑拿到的域不对。

- `btsow.live`：DNS 解析到 FB IP、TCP 超时；代理下 200 但内容是 `tellme.pw` 那种门户壳页（5.9KB，0 hash）。
- `btsow.com` / `btsow.icu`：HTTP 200 但分别是 1.4KB / 3KB 的 SPA 静态壳，`/search/ubuntu` 在 `.icu` 上是 404；`curl_cffi` 也只拿到壳页。
- 门户 `https://tellme.pw/bts` **【实测】** 200，列出的当前域是 `https://btsow.com` 和 `https://btsow.garden`——注意 `btsow.py` 的 `_FALLBACK_DOMAINS` 硬编码的是早已失效的 `btsow.live`。
- **【实测】** 真正可用的是 `https://btsow.garden/search/ubuntu`：Playwright 渲染后得到 26KB 页面和 **30 个 infohash**。直连 `btsow.garden` 只返回 1.4KB 壳页，代理下同样；也就是**必须靠浏览器渲染执行 JS**。

**有没有办法变可用**：

1. **【实测可行，小–中改动】换域 + 强制无头渲染**：`_FALLBACK_DOMAINS` 改为 `("https://btsow.garden", "https://btsow.com")`，并对 `.garden` 始终走 `headless.get_html()`（项目已有 `headless.py`）。`btsow.py` 已有 `RUNTIME["headless"]` 开关和 `_headless_search` 实现，只需把默认域换成 `.garden` 并让渲染成为该域的默认路径。
2. **【实测可行】代理**：代理下 `.garden` 的无头渲染也通（上面的 Playwright 测试就是走 `10808`）；直连下 `.garden` 静态取页仍是壳页。
3. **【实测无效】`curl_cffi`**：只能拿到 1.4KB 壳页，不执行 JS。
4. **注意**：`tellme.pw` 门户本身直连/代理都通，但只能拿到域列表，不能当搜索结果源。

**结论**：**值得救但优先级低于前几项**（P1，依赖 Playwright 组件包；`use_headless` 默认开，但打包用户需装 headless_addon）。救活后可把 `enabled_by_default` 从 False 改回 True。

### 1.8 Heimacili（heimacili.org）

**不可用的具体原因【实测】**：**Cloudflare Turnstile 挑战，不是超时误判**。

- 首页直连 200，5.6KB，含真实"黑马磁力"标题；但**搜索页** `/search?keyword=ubuntu` 对 urllib 是 403，对 curl_cffi 是超时/403；
- 走代理首页 200，搜索页 403；
- **【实测】Playwright Chromium（headless，经 `10808` 代理）渲染搜索页后，最终页面仍是 `Just a moment...`**，含 `challenge-platform` / `turnstile` 标记，0 个 infohash。现有 `headless.py` 的渲染能力打不过这层 CF 挑战。

**有没有办法变可用**：

1. **降低频率/换 UA/换 header**：无效，CF 挑战在 JS/浏览器指纹层，不是简单 WAF。
2. **【实测无效】curl_cffi Chrome 指纹**：超时或 403，无改善。
3. **【实测无效】Playwright**：停在 Turnstile。到这里必须明确边界：**不承诺绕过 Cloudflare Turnstile**——这是业界难题，第三方付费服务也不保证长期可用，本项目不应引入。
4. **【可行但成本高、风险高】人工过一次验证并复用 cookie**（类似 `javdb.py::session_login` 的持久化 profile）：理论上可让用户手动点一次 Turnstile 后复用会话，但 CF 会定期重验、IP 变化会失效，且自动化绕过可能违反站点 ToS。**不建议投入**。
5. **换镜像**：`fallback_domains` 目前只有自己；本次未找到可用的官方镜像域名，不编造。

**结论**：**不建议救**。保持 `enabled_by_default=False`，最好从默认列表移除，避免红点。

### 1.9 Btmovi（btmovi.cyou / btmovi.icu）

**不可用的具体原因【实测】**：**搜索页服务端 403（nginx + Cloudflare），且无头同样 403**。

- `btmovi.cyou` DNS/TCP/TLS 正常，首页直连 200（2.5KB，标题"磁力蜘蛛"），但 `/search?keyword=ubuntu` 对 urllib 是读超时、对 curl_cffi 是 **HTTP 403**、对 Playwright 无头也是 **403**；
- `btmovi.icu` 直连 TLS 握手超时；
- 走代理首页 200、搜索页仍 403。

**有没有办法变可用**：

1. **代理**：无效（403 是服务端拒绝，不是网络不可达）。
2. **curl_cffi / 换 UA / 降频**：无效，403 页面带 Cloudflare insights beacon，属于边缘规则；本次未找到能稳定通过的浏览器指纹组合。
3. **Playwright**：实测 403，同 1.8 的结论。
4. **换域**：未找到可用新域；`health.py` 里 `EXTRA_CANDIDATES` 还列着 `btmovi.icu`，但它 TLS 都过不去。

**结论**：**不建议救**。保持默认关闭/移除，避免红点。

---

## 2. 自动代理探测方案（解决"用户其实有代理只是没在软件里配"）

### 2.1 为什么必须做：本次实测就是活案例

用户的 MagnetSearch 一直直连、9 个源红一片；但 Windows 系统代理已经开了 `127.0.0.1:10808`（v2rayN/xray），而且 `nyaa/dmhy/bitsearch/solid` 走它能立刻出结果。**当前代码显式屏蔽系统代理**（`base.py::_opener_for("")` 的 `ProxyHandler({})`），所以用户哪怕有代理，应用也不会用。

### 2.2 具体设计（按优先级顺序探测，命中即停）

新增 `magent/proxy_detect.py`（或并入 `config.py`），提供 `detect_proxy() -> str`：

1. **读 Windows 系统代理设置（最准确，零扫描）**：
   - `winreg.OpenKey(HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")`，读 `ProxyEnable`、`ProxyServer`、`ProxyOverride`。
   - 若 `ProxyEnable==1` 且 `ProxyServer` 非空（形如 `127.0.0.1:10808` 或 `socks=127.0.0.1:10808`），解析出 host/port，先做 TCP 连通探测（复用 `health.proxy_alive` 逻辑），通则返回 `http://host:port`（SOCKS5 则拼 `socks5://host:port`）。
   - 遵守 `ProxyOverride`/`<local>`：只对本机/私网地址绕过；探测目标都是公网域名，不冲突。
   - 同时考虑环境变量 `HTTP_PROXY`/`HTTPS_PROXY`/`ALL_PROXY`（Unix/WSL 场景）。
2. **扫描常见本地端口（系统代理未开但代理软件在跑时）**：
   - 候选顺序：`7890`（Clash 默认）、`7897`（Clash Verge/Mihomo 常见）、`10809`（v2rayN HTTP）、`10808`（v2rayN SOCKS，本次实测端口）、`1080`、`20171`（Clash Verge 随机）、`2080`、`33210`（Sing-box 常见）等。
   - 对每个 `127.0.0.1:port` 做 `socket.create_connection(timeout=0.2)`；**并发或串行都很快**（本机拒绝连接是即时返回，本次实测 7897 为 WinError 10061）。
   - 命中端口后，用一次 **低风险 HTTP 探针**判定它是不是代理而非普通服务：请求 `http://detectportal.firefox.com/` 或 `http://www.gstatic.com/generate_204`（无登录、无隐私上下文；只发一个 GET，不携带任何用户数据），期望 HTTP 2xx/3xx 且耗时 <3s。若代理返回 407（需认证）则跳过。
3. **探测时机**：
   - 首次启动、且 `config.proxy` 为空时自动探测一次；结果写入内存（不写回 `config.json`，避免"偷偷改用户配置"），并触发一次源健康检查刷新。
   - 配置页代理输入框旁显示灰色占位提示："已自动检测到本机代理 http://127.0.0.1:10808（v2rayN）"，可一键"采用"写入配置；给出"关闭自动探测"开关（默认开）。
   - 搜索过程中若检测到代理失效（端口不再监听），沿用 `base.py` 现有的 `_proxy_alive_cache` 自动降级直连机制。

### 2.3 隐私与误判风险评估

- **隐私**：TCP 端口探测只连 `127.0.0.1`，不上传任何数据；HTTP 探针只访问一个无Cookie的公共连通性 URL，不携带用户关键词。风险低。
- **误判**：
  - 本机 `1080`/`10808` 也可能是 SSH 隧道、游戏加速器、数据库等，不是 HTTP 代理——用上面的"见不到 204/2xx 即跳过"探针过滤。
  - 系统代理开了但规则是 PAC 按域名分流（读 `AutoConfigURL`）——当前设计只取静态 `ProxyServer`，PAC 域名分流无法直接复用；在 UI 提示"检测到 PAC 代理，建议手动填入出口地址"，不强行解析 PAC。
  - 代理软件开着但"全局/规则"模式拒绝本机以外流量——探针能区分（连得上但外网 2xx 失败），不采用。
  - 自动采用代理后，**国内直连源**（apibay/0cili/heimabo/Torrents-CSV）也会被代理转发，可能变慢或在某些规则下不通——沿用 `base.py` 的"代理死了才降级直连"不够，建议对每个源保留现有 `need_proxy` 语义：自动探测到的代理只给 `need_proxy=True` 的源用，直连源仍走 `ProxyHandler({})`，避免破坏现有能用的源。
- **成本**：新增代码约 100–150 行，无新依赖。

---

## 3. 统一复活手段的成本排序（curl_cffi / 镜像 / 无头 / 降频 / 代理）

| 手段 | 实施方式 | 实测对哪些源有效 | 对哪些无效 | 成本 |
|---|---|---|---|---|
| **自动发现并使用本机代理** | 第 2 节设计；对 `need_proxy=True` 源启用 | nyaa、dmhy、bitsearch、solid（全部实测 200 + 真实 hash） | knaben（404）、heimacili/btmovi（403/CF）、btsow（壳页） | 低（100–150 行，无新依赖） |
| **换 API/镜像端点** | yts→`movies-api.accel.li`；btsow→`btsow.garden`；nyaa 加 `nyaa.net` 镜像 | yts、btsow、nyaa.net（实测） | knaben（没找到有效新端点） | 低–中（改常量 + btsow 需渲染） |
| **`curl_cffi` Chrome TLS 指纹** | 项目已有 0.16.3，`javdb.py` 有 urllib→cffi 回退范式 | 本次 9 个红点里**无一被救活**；此前 `RESEARCH_v2_more_sources.md` 里 EZTV 靠它可用 | nyaa/dmhy/bitsearch/solid/knaben/yts 老域、heimacili、btmovi | 低（但本轮收益为 0，不建议为这些源引入） |
| **Playwright 无头渲染** | `headless.get_html()`，已有 `use_headless` 开关 | btsow.garden（实测 30 hash） | heimacili（停在 Turnstile）、btmovi（403） | 中（依赖组件包，串行执行器） |
| **降频 / 换 UA / 加 header** | 修改 `_http_get` 默认 headers 或加延迟 | 对本次 9 个源均无证据有效 | 除了 btsow/knaben 这类壳页/API 404，其他都是 TCP 层问题 | 低但无效，不推荐 |
| **付费/半自动绕过 CF Turnstile** | 第三方服务或人工过验证复用 cookie | 本次未验证 | heimacili 理论上可能，但**不承诺**能绕过 | 高、有 ToS/隐私风险，**不建议** |

---

## 4. 健康检查口径修正（避免红/黄误判）

**【代码】** 当前 `magent/health.py::check_source()` 与 `base.SearchSource.probe()` 有三个口径问题，建议随本次复活一起改：

1. **未配置代理时不应把"需代理源"判红**：`health.check_source()` 在 `proxy=""` 且直连失败时直接返回 `STATE_FAIL`。应改为：先查自动探测结果，若检测到可用代理则走代理探测并返回 `STATE_PROXY`（黄），否则在详情里注明"本机未发现可用代理"，而不是简单标红。
2. **健康检查超时过短**：`main_window._health_task` 对非慢源统一 5s，但 `nyaa.net` 实测 5.3–8.5s、`api.knaben.eu` TLS 后 HTTP 16.9s。建议对 `need_proxy=True` 的源与健康检查统一 8–10s，或者复用 `web_timeout`。
3. **HTTP 200 不等于可用**：`SearchSource.probe()` 只要 marker 命中就判 ✅。建议对搜索型源把 probe_url 指向**实际搜索/API 端点**（绝大多数已经是），并在 probe 里可选校验"响应中至少含 1 个 infohash 或 JSON 数据字段"，避免 `heimacili` 首页 200 被误判为绿。

---

## 5. 优先级清单与最终建议

### 5.1 值得花力气救（投入产出比高）

| 优先级 | 源 | 具体动作 | 预期收益 |
|---|---|---|---|
| **P0-1** | `nyaa`、`dmhy`、`bitsearch`、`solid` | 实现第 2 节自动代理探测；对 `need_proxy=True` 源自动采用 | 本机实测 4 个源全部从红变有效，其中 bitsearch 恢复深翻页 |
| **P0-2** | `yts` | `_MIRRORS` 换 `movies-api.accel.li`，保留 `.lt/.bz` 作兜底 | 单点常量改动，实测 16 部电影/9 个 hash |
| **P1-1** | `btsow` | `_FALLBACK_DOMAINS` 换 `.garden`，默认走无头渲染；成功后恢复默认启用 | 实测 30 个 hash，但依赖 Playwright 组件 |
| **P1-2** | `nyaa` 无代理兜底 | 加 `nyaa.net` 镜像竞速 | 无代理用户偶发能出动漫结果，不作为主路径 |

### 5.2 直接放弃（保持默认关闭或从默认列表移除）

| 源 | 结论 | 理由 |
|---|---|---|
| `knaben` | **不建议救** | API 返回 404 `Invalid path`，代理/curl_cffi/换路径均无效，无可用新端点 |
| `heimacili` | **不建议救** | CF Turnstile，Playwright 实测停在 `Just a moment`，不承诺绕过 |
| `btmovi` | **不建议救** | 搜索页服务端 403，无头同样 403，首页 200 属误导 |

### 5.3 对默认列表的具体调整建议

- **保留但在无代理时自动排除**：`nyaa/dmhy/bitsearch/solid/yts`（现有 `sources.select()` 已按 `need_proxy=True` + 空代理排除，配合自动探测后会在检测到代理时自动重新纳入）。
- **改常量后恢复默认启用**：`btsow`（前提：接入 `.garden` + 无头渲染路径）。
- **从默认列表移除或保持 `enabled_by_default=False`**：`knaben`、`heimacili`、`btmovi`。三者当前在 `SOURCES` 里仍是"注册但默认关闭"，健康面板仍会显示红点——建议健康面板对 `enabled_by_default=False` 且用户未手动启用的源默认折叠，或在Tooltip 注明"已停用（站点不可用）"，避免用户把"主动停用的源"误读成"软件坏了"。

### 5.4 一句话回答用户

> "不可用的源"里，四个（nyaa/dmhy/bitsearch/solid）其实**你机器上已经有可用代理（`127.0.0.1:10808`，v2rayN），只是 MagnetSearch 没用它**——这是最容易修的；yts 是官方 API 换域名了，改一行 URL 就能救；btsow 是域名轮换过期，换 `.garden` 并用无头渲染能救；knaben 是接口 404 下线，heimacili/btmovi 是 CF 挑战/403，这三个**不建议救**。curl_cffi 对这 9 个源无一有效；Playwright 只救得了 btsow。

---

## 附录 A：本次实测环境与证据索引

- 时间：2026-12-21；OS：Windows 11 Enterprise LTSC 2024；Python 3.12.2；curl_cffi 0.16.3；playwright 已安装且 Chromium 内核存在。
- 本机代理现状：`ProxyEnable=1`、`ProxyServer=127.0.0.1:10808`、监听进程 `xray.exe`（v2rayN）；`7897` 未监听。
- 分层探测脚本（临时）：`C:\Users\candi\AppData\Roaming\orca\chat-scratch\7c3a8dc96c6fc7711436292c973ea386\source_probe\` 下的 `stage_probe.py`、`cffi_probe.py`、`shell_probe.py`、`proxy_probe.py`、`detail_probe.py`、`headless_probe.py`、`final_probe.py`。
- 关键实测数字：nyaa.si 走代理 1.8s/75 hash；dmhy 走代理 2.42MB RSS；bitsearch 双域走代理 20 hash；solid 走代理 20 hash；yts 新域直连 1.9s/16 部电影；knaben API 404 Invalid path；btsow.garden 无头 30 hash；heimacili 无头停在 Turnstile；btmovi 无头 403。

## 附录 B：合规边界

本报告只评测公开搜索接口/页面的技术可达性与解析结构；所有关键词均为 `ubuntu`/`one piece` 等通用词；无头浏览器仅做页面渲染与 HTML 取回，不绕过登录墙、不触碰付费内容、不进行压力测试；对 Cloudflare Turnstile 明确标注"不承诺绕过"。资源合法性由使用者自行判断。
