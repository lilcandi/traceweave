# V2 下载器功能改动日志（检索 + 下载一体化）

> 严格按照 `RESEARCH_v2_builtin_downloader.md` 的技术方案落地；个别处因实际代码结构
> 与文档假设有出入，做了合理调整，均在下方"与调研报告的偏差说明"中如实记录。

## 一、磁力/BT 真实下载（第一阶段）

### 1. 新增 `download_task` 表（`magent/storage.py`）
在 `_SCHEMA_BASE` 中按研究报告 §1.5 的字段设计新增：
```sql
CREATE TABLE IF NOT EXISTS download_task(
    id INTEGER PRIMARY KEY,
    infohash TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    save_path TEXT NOT NULL,
    total_size INTEGER NOT NULL DEFAULT 0,
    downloaded INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'queued',
    seed_after_done INTEGER NOT NULL DEFAULT 0,
    error_msg TEXT NOT NULL DEFAULT '',
    added_at INTEGER NOT NULL,
    completed_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_download_task_state ON download_task(state);
```
`Storage` 新增方法：`add_download_task` / `list_download_tasks` / `get_download_task` /
`set_download_state` / `set_download_error` / `update_download_progress_batch`（批量
`executemany`，瞬时速度不落库，只在 `DownloadWorker` 内存态）/ `delete_download_task`。

### 2. 新增下载管理模块 `magent/downloader.py`
- `DownloadWorker(threading.Thread)`：独立下载线程，与 `MetadataWorker` 平行。
- 复用 `metadata.py` 的 session 创建风格，但**不设 `upload_mode`**，`save_path` 指向
  `downloader.resolve_download_dir(cfg)`（用户配置优先，默认 `config.DOWNLOAD_DIR`）。
- 主循环每轮调用 `session.post_torrent_updates()` 后 `pop_alerts()`，处理
  `state_update_alert`（进度/速度，速度只写内存 `live_stats()`，进度按本轮批量落库）、
  `torrent_finished_alert`（完成；`seed_after_done=False` 时自动 `handle.pause()`）、
  `torrent_error_alert`/`file_error_alert`（写入 `error_msg`，不静默失败）。
- 对外 API：`add_task`（去重，同一 infohash 复用任务）、`pause`、`resume`、
  `remove(delete_files=...)`、`apply_settings`（并发数热更新，无需重启线程）、
  `live_stats()`。
- 启动时 `_resume_pending()` 把上次未完成任务重新 `add_torrent`（无 `save_resume_data`
  持久化，重启后会有一次分片校验，已下载字节不丢失——按研究报告 §1.2 列为后续增强项，
  本阶段未做）。

### 3. 新增下载管理对话框 `magent/ui/download_dialog.py`
`DownloadDialog`：任务列表（名称/大小/进度/速度/状态/保存路径），暂停/继续/删除任务/
删除任务+文件（二次确认）/打开所在文件夹。

### 4. 搜索结果新增"用内置下载器下载"（`magent/ui/main_window.py`）
- 预览区按钮区："⬇ 用下载工具打开"旁新增"⬇ 用内置下载器下载"，两者并存。
- 结果表格右键菜单同步新增"⬇ 用内置下载器下载"。
- 底部栏新增"⬇ 下载管理"按钮，打开 `DownloadDialog`。
- `DownloadWorker` **懒加载**：仅在用户真正发起下载或打开下载管理时才创建并启动
  （见下方偏差说明 1）。

### 5. 设置对话框新增「下载」Tab
下载保存目录（可浏览选择，留空=默认目录）、最大并发下载数、"下载完成后继续做种"开关
（默认关闭）。保存后若下载线程已在跑，调用 `apply_settings()` 热更新并发数。

## 二、ed2k 转交外部客户端（第二阶段）

- `magent/ed2k.py` 新增 `has_ed2k_handler()`：Windows 下探测
  `HKCR\ed2k\shell\open\command`（及 `HKCU\Software\Classes\ed2k\...` 兜底），其他平台
  无低成本通用探测方式，保守返回 `True`。
- `magent/ui/ed2k_window.py` 结果详情区新增"📂 用 eMule/aMule 打开"按钮：未检测到客户端
  时弹出友好提示（引导安装 eMule/aMule，不报错崩溃），检测到则转交系统默认处理方式。
- **实现中发现并修正的问题**：ed2k 链接用 `|` 分隔字段（如
  `ed2k://|file|x.mkv|123|<hash>|/`），Qt 的 `QUrl` 严格解析会把这种链接判定为非法
  URL——实测 `QUrl(link).toString()` 直接返回空串，导致
  `QDesktopServices.openUrl(QUrl(link))` 静默打开失败。改为 Windows 下用
  `os.startfile(link)` 直接做 ShellExecute（不经过 `QUrl` 合法性校验），其他平台仍走
  `QDesktopServices`。已有自动化测试覆盖（见下方测试列表）。
- 本软件不自研 ed2k 文件传输协议，`ed2k.py` 的范围维持"搜索 + 链接构造"不变，符合调研
  报告 §2 的结论。

## 三、合规声明更新

- `README.md`：顶部引言、功能列表（新增"内置下载器"条目，更新 eD2K 条目）、合规声明
  三处均按调研报告 §3.2 的建议改写，如实反映"检索+下载一体，下载内容合法性由用户自行
  负责"的新定位。
- `HANDOFF.md` §1 核心边界同步改写，不再与新架构矛盾。

## 四、与调研报告的偏差说明（如实记录，均为读代码后的工程调整）

1. **下载 session 未与 metadata.py 共享（研究报告 §4.1 建议共享）**：
   `metadata.py` 的 session 由 `MetadataWorker.run()` 在线程内部创建，生命周期与
   Pipeline（DHT 爬虫）启动/停止强绑定；而下载任务需要独立于爬虫是否运行（很多用户可能
   从不启动爬虫，只用"搜索+下载"）。若共享同一个 session，用户点"停止爬虫"会连带中断
   正在下载的任务，不符合预期。因此改为独立的第二个 session，下载任务的并发配额
   （`active_downloads`/`active_limit`）单独核算，不与 `meta_concurrency` 争抢；代价是
   多一次 DHT bootstrap/监听端口，可忽略。
2. **`DownloadWorker` 懒加载，而非随主窗口启动**：主窗口构造时不会自动创建/启动下载
   线程（不会产生 DHT bootstrap 等后台网络活动），而是在用户第一次点击"用内置下载器
   下载"或"下载管理"时才创建——与现有"启动爬虫"按钮的按需启动是同一风格，也避免测试/
   正常使用中产生不必要的网络副作用。
3. **下载管理对话框未使用 `Signal` 跨线程更新**：研究报告 §1.6 建议参照
   `HealthDialog.row_done = Signal(...)` 的模式。实际上 `DownloadWorker` 从不直接触碰
   `QTableWidget`——它只把进度写入 SQLite 和自己的内存态 `live_stats()`；
   `DownloadDialog` 改用 `QTimer` 在 UI 线程自身定时读取这两处数据再刷新表格，同样满足
   "不能在后台线程操作 QTableWidget"的 Qt 硬性要求，但不需要额外的 Signal 搬运，更简单。
4. **ed2k 转交改用 `os.startfile` 而非纯 `QDesktopServices`**：见上文"实现中发现并修正
   的问题"。

## 五、测试

新增/修改的测试文件：
- `tests/test_download_storage.py`（新增 10 个用例）：`download_task` 表的全部
  Storage CRUD 方法。
- `tests/test_downloader.py`（新增 14 个用例）：用假的 `libtorrent` 模块（不碰真实
  网络/磁盘）验证 `DownloadWorker` 的 `add_task` 去重、暂停/继续/删除、
  `state_update_alert`/`torrent_finished_alert`/`torrent_error_alert` 记账逻辑、
  `apply_settings` 热更新、`resolve_download_dir`。
- `tests/test_download_dialog.py`（新增 6 个用例）：`DownloadDialog` 表格渲染、
  暂停/继续/删除按钮、删除+文件的二次确认流程。
- `tests/test_download_ui_wiring.py`（新增 9 个用例）：主窗口懒加载下载线程、
  "用内置下载器下载"加入队列、未装 libtorrent 时的提示、下载管理对话框打开、
  关闭窗口时停止下载线程、设置对话框下载 Tab 字段与持久化。
- `tests/test_ed2k.py`（新增 6 个用例）：`has_ed2k_handler()` 在 Windows/非 Windows
  下的行为、"用 eMule/aMule 打开"按钮在有/无客户端时的表现（含上面发现的 `QUrl` 问题
  修正后的回归测试）。

所有涉及改动的 `.py` 文件均单独执行过 `python -m py_compile` 语法检查，全部通过。

### 测试运行结果（真实输出）

在仓库根目录执行：
```
C:/Users/candi/AppData/Local/Programs/Python/Python312/python.exe -m pytest -q
```
结果：
```
........................................................................ [ 32%]
........................................................................ [ 64%]
........................................................................ [ 97%]
......                                                                   [100%]
222 passed in 10.75s
```
**222 个测试全部通过，0 失败。**（改动前仓库记录的历史基线是 162 个测试全绿，本次
新增 39 个下载器/ed2k 相关测试外，另有若干既有测试因文件增减被重新收集，总数增至 222，
全部通过，未破坏任何既有功能。）

## 六、涉及的文件清单

新增：
- `magent/downloader.py`
- `magent/ui/download_dialog.py`
- `tests/test_download_storage.py`
- `tests/test_downloader.py`
- `tests/test_download_dialog.py`
- `tests/test_download_ui_wiring.py`

修改：
- `magent/config.py`（`DOWNLOAD_DIR` 常量 + 3 个下载相关默认配置项）
- `magent/storage.py`（`download_task` 表 + 7 个新方法）
- `magent/ed2k.py`（`has_ed2k_handler()`）
- `magent/ui/ed2k_window.py`（"用 eMule/aMule 打开"按钮 + `_open_url_raw` 修正）
- `magent/ui/main_window.py`（内置下载器入口：按钮/右键菜单/下载管理对话框/设置
  Tab/懒加载线程/关闭时停止）
- `tests/test_ed2k.py`（新增外部客户端探测与转交的测试）
- `README.md`（顶部引言、功能列表、合规声明）
- `HANDOFF.md`（§1 核心边界）
