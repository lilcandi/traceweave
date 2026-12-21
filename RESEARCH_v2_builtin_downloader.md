# v2.0 产品方向调研：内置下载器（磁力/BT + ed2k）

> 调研背景：项目定位从「纯检索工具」升级为「检索+下载一体」，需要内置开源下载器，覆盖磁力链接（BT）与 ed2k 链接。
> 本次调研基于对 `magent/metadata.py`、`magent/storage.py`、`magent/pipeline.py`、`magent/ed2k.py`、`magent/ui/ed2k_window.py`、`magent/ui/health_dialog.py`、`magent/ui/subs_dialog.py`、`README.md`、`HANDOFF.md`、`pyproject.toml`/`requirements.txt` 的实际代码阅读，不是泛泛而谈。

---

## 1. 磁力/BT 下载方案

### 1.1 复用现有 libtorrent session：可行，且是成本最低的路径

`magent/metadata.py` 里的 `_make_session()` 已经做好了一个可直接复用的 libtorrent session：关闭了 UPnP/NAT-PMP/LSD、设置了 `connections_limit`/`active_limit`、挂好了 DHT bootstrap 节点。当前「只拉元数据」的关键在 `_fill()` 里的这一行：

```python
atp.flags |= lt.torrent_flags.upload_mode  # 关键：只取元数据不取内容
```

升级成真下载引擎，核心改动是**新增一条下载路径**，而不是改掉现有的元数据抓取路径——两者并存：元数据抓取继续用 `upload_mode` + 临时目录（`config.META_TMP_DIR`）+ 短超时（`meta_timeout`）+ 抓到即删种；下载任务则是新的 `add_torrent` 调用，不设 `upload_mode`，`save_path` 指向用户配置的下载目录，且不设短超时、不自动删除。两条路径可以共享同一个 session（见第 4 节的取舍分析），通过 `atp.flags` 和 `save_path` 的不同组合区分。

### 1.2 需要新增的 alert 监听

现有 `alert_mask` 只有 `status_notification | error_notification`，且只处理了 `metadata_received_alert`。升级下载功能需要：

| Alert | 用途 | 注意事项 |
|---|---|---|
| `metadata_received_alert`（已有） | 下载任务也需要先拿到 torrent_info 才能知道文件清单/总大小 | 复用现有 `_extract()` 逻辑即可 |
| `state_update_alert` | 拿到每个 handle 的下载进度（`status.progress`）、下载/上传速度（`download_rate`/`upload_rate`）、peer 数 | **不会自动产生**：必须在轮询循环里定期调用 `ses.post_torrent_updates()`，否则这个 alert 永远不触发，这是最容易漏掉的一步 |
| `torrent_finished_alert` | 判定下载完成，触发「移动完成文件/是否继续做种」的后续逻辑 | 完成后若 `seed_after_done=False`，紧接着调用 `handle.pause()` 或直接 `set_upload_mode(True)` 停止上传 |
| `torrent_error_alert` / `file_error_alert` | 磁盘满、无写权限、路径非法等下载期错误要能呈现给用户，不能静默失败 | 现有 `_pump()` 对失败只是 `bump_attempts`，下载任务需要把错误文本写回 `download_task.error_msg` 供 UI 展示 |
| `torrent_removed_alert` | 用户主动删除任务后的确认回调，避免内存态字典残留野指针 | 配合 `ses.remove_torrent()` 使用 |
| `save_resume_data_alert` + 主动调用 `handle.save_resume_data()` | 支持「暂停后关闭程序再打开仍能继续」——否则每次重启都要重新做种子/peer 发现 | 若第一阶段不做「跨程序重启续传」，可以先跳过，列为后续增强项 |

### 1.3 暂停/继续/删除

- **暂停**：`handle.pause()`，task 状态置为 `paused`。
- **继续**：`handle.resume()`，task 状态置为 `downloading`。
- **删除**：`ses.remove_torrent(handle, lt.options_t.delete_files)`（删任务+删文件）或不带 flag（只删任务保留已下载文件）——UI 上应该给用户这两个选项的二选一，而不是只有一种行为（这也是很多下载器踩过的「删任务顺手删文件」的坑）。

### 1.4 下载完成后文件去哪 / 做种开关

- 新增 `config.json` 字段 `download_dir`，默认建议 `data/downloads`（打包版对应 `%LOCALAPPDATA%\magent\downloads`），`save_path` 直接指向这里，不再复用 `META_TMP_DIR`。
- 做种开关：建议**默认「完成后自动停止上传」**（更贴近普通用户预期，也弱化「持续分发」带来的合规模糊地带），同时在设置里提供一个全局开关「下载完成后继续做种」，默认关闭，交给愿意回馈的用户自行打开。

### 1.5 最小任务队列设计（复用 `storage.py` 的「DB 即队列」风格）

新增一张表 `download_task`，字段参照现有 `torrent` 表的设计哲学（状态落库、worker 轮询状态机）：

```sql
CREATE TABLE IF NOT EXISTS download_task(
    id INTEGER PRIMARY KEY,
    infohash TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    save_path TEXT NOT NULL,
    total_size INTEGER NOT NULL DEFAULT 0,
    downloaded INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'queued',  -- queued/downloading/paused/completed/error/removed
    seed_after_done INTEGER NOT NULL DEFAULT 0,
    error_msg TEXT NOT NULL DEFAULT '',
    added_at INTEGER NOT NULL,
    completed_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_download_task_state ON download_task(state);
```

worker 侧的结构可以直接照抄 `metadata.py` 的 `inflight: dict[str, list]` 模式：一个新的 `DownloadWorker` 线程轮询 `state='queued'` 的行 → `add_torrent()` → 维护 `handle <-> task_id` 的内存映射 → `state_update_alert` 到来时更新进度，**但不要每个 alert 都写一次盘**——参照 `pipeline.py` 里 `_writer_loop` 的批量写入节奏（`_WRITE_BATCH`/`_WRITE_INTERVAL`），进度字段按固定间隔（比如 1 秒）批量 `UPDATE` 一次即可，瞬时速度可以完全不落库、只保留在内存态供 UI 轮询展示。

### 1.6 下载管理 UI 的最小改动方案

`magent/ui/health_dialog.py` 和 `magent/ui/subs_dialog.py` 已经给出了一个很清晰、可直接复制的「独立窗口」范式：`QDialog` + `QTableWidget` + 专属 `ThreadPoolExecutor`（或这里是复用 DownloadWorker 线程）+ `Signal` 做跨线程 UI 更新 + `closeEvent` 里收尾后台资源。新增 `magent/ui/download_dialog.py` 可以完全照这个范式写：

- 列：名称 / 大小 / 进度（百分比或进度条） / 速度 / 状态 / 操作（暂停·继续·删除·打开所在文件夹）
- 跨线程更新用类似 `HealthDialog.row_done = Signal(...)` 的模式，而不是直接在后台线程操作 `QTableWidget`（这正是现有两个对话框反复强调、也是 Qt 的硬性要求）。
- 入口：主窗口底部栏新增「⬇ 下载管理」按钮；搜索结果右键菜单在现有「用下载工具打开」（交给系统默认 BT 客户端）旁边新增「内置下载」选项，两者并存，不强制替换用户既有习惯。

---

## 2. ed2k 下载方案

### 2.1 候选开源方案逐一评估

| 候选 | 语言/许可证 | 维护活跃度 | Python 绑定 | Windows/PyInstaller 可行性 |
|---|---|---|---|---|
| **libed2k**（GitHub，仿照 libtorrent-rasterbar 架构、基于 Boost.Asio 的 ed2k/BT 混合库） | C++，许可证条款需逐版本核实（不同分支历史上出现过 BSD 风格与 GPL 风格混用的情况） | 低——没有看到近年活跃提交，社区规模很小，长期处于「能跑但少人维护」状态 | **没有官方 Python 绑定**，需要自己用 pybind11/boost.python 从零封装，工作量不小且后续升级 libed2k 版本要跟着重新适配封装层 | Windows 下没有现成预编译 wheel，需要自己用 MSVC + 编译好的 Boost 静态/动态库从源码构建；PyInstaller 打包这种自编译 C 扩展要手动收集其依赖 DLL，体积与维护成本都不低 |
| **aMule 核心网络层剥离复用** | C++，GPLv2 | aMule 项目本身仍有低频维护，但「核心网络层」从未被设计成可独立剥离的库 | 无 | aMule 的 ed2k 协议栈与 wxWidgets GUI、daemon 进程架构深度耦合，剥离出一个干净的「可嵌入下载库」在工程上接近「在 aMule 代码基础上做大手术」，而不是常规意义的「引入依赖」 |
| **现成 Python ed2k 下载库（PyPI 生态）** | — | 没有找到成熟、仍在维护、覆盖真实文件传输协议（block request / 分片校验 AICH / source exchange）的包；零星能搜到的「ed2k」相关 Python 代码基本只做链接解析或 hash 计算，**不是下载客户端** | — | — |

### 2.2 如实结论：目前没有成熟、仍在维护、许可证友好、可以直接内置的开源 ed2k 下载库

这不是调研不够深入，而是 ed2k 生态本身的现实——eDonkey/eD2K 网络的主力客户端长期只有 eMule（Windows）和 aMule（跨平台），两者都是「完整桌面应用」形态，从未沉淀出一个被广泛复用的「嵌入式下载库」。强行把 libed2k 这类低活跃度库内置，意味着团队要自己扛起协议栈维护责任（包括 block request、分片校验 AICH、source exchange、partfile 管理等比纯搜索协议复杂得多的部分），这与项目当前「纯 Python + 轻量 C 扩展依赖」的工程策略明显不匹配，不建议为了「功能齐全」而勉强内置。

### 2.3 替代方案：转交外部客户端，而不是重新实现 ed2k 协议栈

`magent/ed2k.py` 当前实现的只是 ed2k **服务器搜索协议**（登录 `0x01`、搜索 `0x16`/`0x21`、结果 `0x33`），完全没有涉及 ed2k 的**文件传输协议**（客户端间的 `hello`/block request/source exchange 等）——这部分从零实现的工程量和风险，比「内置磁力下载」要高出一个数量级。更务实的路线是：

1. 检测用户本机是否安装了 eMule 或 aMule（Windows 下可探测常见安装路径/注册表项，如 `HKCU\Software\eMule`）。
2. 若已安装：在 ed2k 搜索结果旁新增「用 eMule/aMule 打开」按钮——ed2k 本身是注册过的 URI 协议（`ed2k://`），系统关联或命令行参数传递均可把链接转交给已安装的客户端处理，复用的是系统能力而不是重新造协议栈，风格上也和 README 里「用下载工具打开」磁力链接的既有设计完全一致。
3. 若未安装：提示用户「需要安装 eMule 或 aMule 才能下载 ed2k 资源」，并保留「复制链接」路径作为兜底（即现状）。
4. 本软件内**不**实现 ed2k 文件传输协议；`ed2k.py` 的范围维持在「搜索 + 链接构造」。

---

## 3. 产品合规声明变更

### 3.1 需要改写的具体位置

| 文件 | 位置 | 现有措辞 |
|---|---|---|
| `README.md` | 第 3 行（顶部引言） | 「只索引 DHT 网络中的磁力链接元数据（infohash / 文件名 / 大小），**不含任何下载功能**。」 |
| `README.md` | 第 9 行（功能列表「元数据自动抓取」条目） | 「通过 BEP-9 ut_metadata 向 peer 获取真实文件名与文件清单（`upload_mode`，不下载内容）」——这句话描述的实现细节本身也会随本次升级变化，需要同步改 |
| `README.md` | 第 212–214 行（「合规声明」章节） | 「本工具仅检索与展示公开 DHT 网络中的元数据索引，不提供、不加速、不代理任何内容文件的下载。请仅将本工具用于有版权许可或合法共享的资源检索，遵守所在地区法律法规；下载行为请使用独立 BT 客户端（如 qBittorrent）并自行承担合规责任。」 |
| `HANDOFF.md` | 第 14–16 行（§1 项目定位「核心边界」） | 「核心边界：**只搜索和展示磁力链接元数据，不下载任何内容文件**（字幕 .srt 下载除外，属用户明确需求）。」——这是项目最高层级的定位声明，优先级最高，必须同步改写，否则会和新架构直接矛盾 |

### 3.2 建议的新表述（草稿，供产品决策时参考/微调）

**README.md 顶部引言**（替换第 3 行）：
> 索引 DHT 网络中的磁力链接元数据（infohash / 文件名 / 大小），并内置下载引擎支持直接下载磁力（BT）链接；ed2k 链接提供搜索与一键转交外部客户端（eMule/aMule）下载。

**README.md 合规声明**（替换第 212–214 行）：
> 本工具提供公开 DHT/eD2K 网络中的资源检索，并内置基于开源 libtorrent 的下载引擎，支持用户主动发起磁力链接下载；ed2k 链接的实际下载由用户本机已安装的 eMule/aMule 等客户端完成，本工具仅负责搜索与转交，不参与、不加速、不代理内容文件的网络传输环节。请仅将本工具用于有版权许可或合法共享的资源，遵守所在地区法律法规；对所下载内容的合法性与合规性，由用户自行判断并承担全部责任。

**HANDOFF.md §1 核心边界**（替换第 14–16 行）：
> 核心边界（v2.0 起）：提供磁力/eD2K 资源检索，并内置磁力链接下载能力（基于 libtorrent）；ed2k 链接通过转交本机已安装的 eMule/aMule 完成下载，本项目不自行实现 ed2k 文件传输协议。用户对所下载内容的合法性自行负责。

---

## 4. 架构与打包影响

### 4.1 对现有三线程 Pipeline 架构的影响

`magent/pipeline.py` 当前编排的是 Spider / DbWriter / MetadataWorker 三个线程，共享同一个 `stop: threading.Event` 和 `stats` 字典（既有架构讨论见 `TECH_DESIGN.md`/既有的管线调研文档，这里不重复展开）。下载功能建议**新增一个独立的 `DownloadWorker` 线程**，结构上与 `MetadataWorker` 平行，而不是把下载任务塞进 `MetadataWorker` 复用同一套 `inflight` 字典/超时逻辑——原因是两者的资源特征完全不同：元数据抓取是「秒级到分钟级超时、抓完即弃」，下载任务是「可能持续数小时、需要长期占用带宽与 `active_limit` 配额」。如果混用同一套并发槽位（`active_limit = meta_concurrency + 20`），长期挂着的下载任务会持续挤占这个配额，导致爬虫的元数据抓取吞吐下降。

**线程池 vs 独立维护**：下载任务不建议和爬虫 Pipeline 共享线程池/并发配额，但建议**共享同一个 libtorrent session**（而不是新开第二个 session）——原因是 session 本身比较「重」（会各自做 DHT bootstrap、各自监听端口），同进程内开两个 session 容易造成端口冲突和双份 DHT 流量；更可行的做法是在同一个 session 内，把下载任务与元数据抓取的 `active_limit` 预算分开核算（例如下载任务单独限制「同时最多 N 个」，不与 `meta_concurrency` 共用配额），逻辑上隔离，物理上共用一份 session 资源。

### 4.2 对打包体积/依赖的影响

按本报告第 1、2 节的结论（磁力下载复用现有 libtorrent 依赖；ed2k 下载走转交外部客户端而非自研协议栈），**本次升级不需要新增任何 Python 依赖**，`pyproject.toml`/`requirements.txt` 现有的 `libtorrent`/`PySide6-Essentials`/`curl_cffi` 三项保持不变，打包体积基本不受影响。

若后续产品决策仍坚持要自研 ed2k 下载（本报告不建议），则需要正视：纯 C++ 库（如 libed2k）在 Windows 平台下**没有现成的预编译 wheel**，必须自行搭建 MSVC + Boost 编译环境产出 `.pyd`，PyInstaller 打包时还要手工处理其依赖 DLL 的收集（`--add-binary`/`--collect-binaries` 之类），这和仓库里已经记录过的「打包环节反复暴雷」的历史教训（`HANDOFF.md` 中打包相关的多次问题）方向一致，风险会叠加，不建议在当前阶段承担。

---

## 5. 复杂度与分阶段建议

| 阶段 | 内容 | 复杂度 | 说明 |
|---|---|---|---|
| **第一阶段** | 磁力/BT 真实下载：扩展 `metadata.py`/新增 `DownloadWorker`、`download_task` 表、下载管理 UI、暂停/继续/删除、合规声明改写 | **中** | 复用现有 libtorrent 依赖，无需新增第三方库；主要工作量在 alert 处理、任务状态机、UI 对话框，技术路径清晰、风险可控 |
| **第二阶段** | ed2k 下载：由「自研协议栈」降级为「检测并转交外部客户端（eMule/aMule）」 | **小** | 调研结论已排除自研路线（第 2 节）；转交方案只需做安装探测 + 协议/命令行转交 + UI 按钮，工作量远小于原始设想 |
| （备选，不建议） | ed2k 下载：自研协议栈（基于 libed2k 封装或剥离 aMule 核心） | **大，且收益不确定** | 需要自写 Python 绑定、Windows 下自行编译、承担协议栈长期维护成本，与项目「轻量依赖」策略冲突，仅在产品侧明确要求「ed2k 必须免客户端下载」时才需要重新评估 |

---

## 附：本次调研直接参考的代码位置

- `magent/metadata.py`：现有 libtorrent session 创建与 `upload_mode` 元数据抓取逻辑
- `magent/storage.py`：`_SCHEMA_BASE`「DB 即队列」设计范式
- `magent/pipeline.py`：三线程编排、`_writer_loop` 批量写入节奏
- `magent/ed2k.py`：ed2k 搜索协议实现范围（无文件传输协议）
- `magent/ui/ed2k_window.py`：ed2k 搜索窗口（仅搜索+复制，无下载）
- `magent/ui/health_dialog.py` / `magent/ui/subs_dialog.py`：独立对话框 + 后台线程 + Signal 跨线程更新的既有范式
- `README.md` 第 3、9、212–214 行；`HANDOFF.md` 第 14–16 行：待改写的合规声明位置
- `pyproject.toml`/`requirements.txt`：当前依赖清单（libtorrent / PySide6-Essentials / curl_cffi）
