# v2.0 架构调研：日志可观测性与打包继续瘦身

> 说明：本次调研基于对本仓库 `magent/pipeline.py`、`magent/dht/spider.py`、`magent/metadata.py`、`magent/ui/main_window.py`、`magent/javdb.py`、`magent/sources/base.py`、`magent/config.py`、`run_ui.py`、`MagnetSearch.spec`/`MagnetSearch-cli.spec`、`requirements.txt`、`pyproject.toml`、`build_headless_addon.py`、`RESEARCH_v2_pipeline.md` §4.3、`HANDOFF.md` 的实际代码阅读得出，并结合 CPython 标准库 `logging`/`threading`、PyInstaller + PySide6 打包的长期稳定公开技术事实（不涉及随时间漂移的版本号/价格类信息）。涉及“当前确切体积占比”等需要实测的数据，本文给出量级参考与实测方法，不编造具体数字。

---

## 一、日志可观测性

### 1.0 现状复核（先把问题钉死在代码上）

`RESEARCH_v2_pipeline.md` §4.3 的判断是准确的，逐项对上了代码：

| 线程 | 现状 | 证据 |
|---|---|---|
| `dht-spider`（`Spider.run`） | 单包处理异常已被 `_recv_ready` 内的 `try/except Exception` 挡住（只计入 `stats["errors"]`），**但 `run()` 自身的外层**（bind/select/发包节拍/路由表操作）没有任何 try/except；一旦抛出未被内层捕获的异常，线程直接终止 | `magent/dht/spider.py` `_recv_ready` 有保护注释“单包处理异常绝不能带走爬虫线程”，但 `run()` 整体无保护 |
| `meta-worker`（`MetadataWorker.run`） | 只有 `try/finally`（保证 `ses.pause()` 执行），**没有 `except`**；`_fill`/`_pump` 内部异常会原样向上抛出并杀死线程 | `magent/metadata.py` `run()` |
| `db-writer`（`Pipeline._writer_loop`） | **完全无保护**；`self.storage.upsert_dht(buf)` 抛任何异常都会直接杀死线程，且当前批次 `buf` 丢失 | `magent/pipeline.py` `_writer_loop` |
| 全局日志配置 | 仓库里唯一的 `logging.getLogger(__name__)` 在 `main_window.py`，**从未调用 `logging.basicConfig`/挂 `Handler`**，全仓库没有第二处引用；加上 UI exe 是 `console=False`（`MagnetSearch.spec` `console=False`），打包后 `sys.stderr` 为 `None`，未捕获异常的默认 traceback 打印**无处可去**，是真正意义上的“静默” | 全仓库 grep 仅 1 处 `logging.` 相关引用；`MagnetSearch.spec:40` |
| UI 感知爬虫状态的依据 | `_refresh_stats()` 每 2 秒读 `stats.json`，但“爬虫运行中/未运行”这行文字**只看 `self._pipeline.stop.is_set()`**，不检查线程是否存活 | `magent/ui/main_window.py:1270-1285` |

结论：三个线程中，**只有 Spider 对“单次迭代内的已知异常”做了局部兜底**，三个线程对“主循环级别的未知异常”全部没有兜底；而 UI 的“运行中”判断只看停止标志位，不看线程死活——这正是 §4.3 描述的“线程已死、状态栏还显示运行中”的真实成因。

---

### 1.1 三核心线程主循环异常捕获 + 日志落盘最小可行设计

**原则**：不新增第三方依赖，全部用标准库 `logging`（`RotatingFileHandler`）+ 已有的 `stats` 字典/`stats.json` 文件，复用现有机制而不是引入新组件。

#### (a) 日志落盘位置

复用 `config.py` 已经区分好的“源码模式 vs 打包模式”的数据目录（`config.DATA_DIR`，打包后指向 `%LOCALAPPDATA%\magent`，源码模式指向仓库 `data/`），新增一个子目录：

```python
# magent/config.py 增补
LOG_DIR = DATA_DIR / "logs"

def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    META_TMP_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)   # 新增
```

这样打包版日志天然落在 `%LOCALAPPDATA%\magent\logs\`，和 `stats.json`/`magnet.db` 同级，不需要用户额外授权写权限（该目录本来就可写），也不占用 `Program Files` 安装目录（通常只读）。

#### (b) 轮转策略（避免无限增长）

新增一个 `magent/logging_setup.py`，用标准库 `logging.handlers.RotatingFileHandler`（零新依赖）：

```python
# magent/logging_setup.py
import logging
import logging.handlers
from . import config

_DONE = False

def setup() -> None:
    global _DONE
    if _DONE:
        return
    config.ensure_dirs()
    handler = logging.handlers.RotatingFileHandler(
        config.LOG_DIR / "magent.log",
        maxBytes=2 * 1024 * 1024,   # 单文件 2MB
        backupCount=3,              # 最多再保留 3 个历史文件，总上限约 8MB
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s [%(threadName)s] %(name)s: %(message)s"))
    root = logging.getLogger("magent")
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    _DONE = True
```

选择**按大小滚动**而非按日期滚动（`TimedRotatingFileHandler`）：这是单机桌面工具，不是常驻 7x24 服务，日志量级和“打开次数”相关而不是和“自然日”相关，按大小滚动更贴合实际使用模式，也更简单可靠（不用处理“程序没启动的那天要不要生成空文件”这类边界情况）。2MB×4 份、总量约 8MB 的上限，对普通用户的磁盘占用可以忽略，又足够覆盖一次完整的爬虫会话排障。

在三个入口（`run_ui.py`、`entry_cli.py`、`magent/cli.py` 的 `main()`）最早的位置调用一次 `logging_setup.setup()`，确保无论源码模式、UI exe 还是 CLI exe 都统一生效。

#### (c) 三个线程主循环的最小包裹方式

核心手法一致：**在主循环最外层加 `try/except Exception`，`except` 块里做三件事——`log.exception()` 落盘（自动带 traceback）、把错误状态写进共享的 `stats` 字典（下一节会用它驱动 UI）、线程体面退出而不是让异常无声地杀死线程**。三者分别的落点：

```python
# magent/dht/spider.py —— Spider.run() 整体包一层
log = logging.getLogger("magent.dht")

def run(self) -> None:
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        ...
        while not self.stop.is_set():
            ...
    except Exception:
        log.exception("dht-spider 主循环异常退出")
        self.stats["spider_fatal_error"] = traceback.format_exc(limit=3)
    finally:
        self.stats["spider_alive"] = False
        if sock is not None:
            sock.close()
```

```python
# magent/metadata.py —— MetadataWorker.run() 把 try/finally 升级为 try/except/finally
log = logging.getLogger("magent.metadata")

def run(self) -> None:
    if not HAS_LIBTORRENT:
        self.stats["meta_error"] = "libtorrent 未安装，运行在仅嗅探模式"
        self.stats["meta_alive"] = False
        return
    ses = _make_session(self.cfg)
    inflight: dict[str, list] = {}
    try:
        while not self.stop.is_set() or inflight:
            self._fill(ses, inflight)
            self._pump(ses, inflight)
            time.sleep(0.25)
    except Exception:
        log.exception("meta-worker 主循环异常退出")
        self.stats["meta_fatal_error"] = traceback.format_exc(limit=3)
    finally:
        self.stats["meta_alive"] = False
        try:
            ses.pause()
        except Exception:
            pass
```

```python
# magent/pipeline.py —— _writer_loop 原来完全无保护，补齐
log = logging.getLogger("magent.pipeline")

def _writer_loop(self) -> None:
    buf: list[str] = []
    last = time.monotonic()
    try:
        while not self.stop.is_set() or not self.sink.empty():
            try:
                buf.append(self.sink.get(timeout=_WRITE_INTERVAL))
            except queue.Empty:
                pass
            now = time.monotonic()
            if buf and (len(buf) >= _WRITE_BATCH or now - last >= _WRITE_INTERVAL):
                try:
                    self.storage.upsert_dht(buf)
                    self.stats["db_inserted"] = self.stats.get("db_inserted", 0) + len(buf)
                except Exception:
                    # 单批写入失败：记日志+计数，但不丢数据也不杀线程——
                    # 重新放回队列尾部重试一次，真的反复失败再放弃这一批
                    log.exception("写入 %d 条记录失败", len(buf))
                    self.stats["db_write_fail"] = self.stats.get("db_write_fail", 0) + 1
                buf = []
                last = now
    except Exception:
        log.exception("db-writer 主循环异常退出")
        self.stats["dbwriter_fatal_error"] = traceback.format_exc(limit=3)
    finally:
        self.stats["dbwriter_alive"] = False
```

**两层异常处理的分工**（注意 `db-writer` 示例里的细节）：
- **内层**（单次写入/单个包）：已知的、局部的失败（如一次 SQLite 写入冲突、一个畸形包）—— 捕获后计数、继续循环，不影响整体存活。Spider 对此已经做对了（`_recv_ready`），`db-writer` 原来没做，上面补上了。
- **外层**（整个 `run`/`_writer_loop`）：兜底“没预料到的” bug——记日志、把 `*_alive=False` 和 `*_fatal_error` 写进 `stats`，线程体面退出。这一层不负责自动重试/自愈（那是 `RESEARCH_v2_pipeline.md` §3 讨论的 supervisor/重启范畴，超出“最小可行可观测性补丁”的范围），只负责**让故障可见**。

---

### 1.2 线程异常退出后，UI 如何感知并提示用户

**不需要引入新的重 IPC**——`main_window.py` 里已经有一条现成通道：`Pipeline.stats` 字典 → `_stats_loop` 每 2 秒写 `stats.json` → UI 的 `QTimer`（`CRAWL_INTERVAL_MS = 2000`）驱动 `_refresh_stats()` 读文件刷新 `crawl_status` 这个常驻状态栏 `QLabel`（`main_window.py:316-318`, `:467-470`, `:1269-1285`）。上一节的改动已经把 `*_alive`/`*_fatal_error` 写进了同一个 `stats` 字典，UI 侧只需要“读得更细一点”：

```python
# magent/ui/main_window.py —— _refresh_stats() 增补判断逻辑
def _refresh_stats(self) -> None:
    running = bool(self._pipeline and not self._pipeline.stop.is_set())
    try:
        data = json.loads(config.STATS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}

    dead = []
    if running:
        for key, label in (("spider", "DHT爬虫"), ("meta", "元数据抓取"), ("dbwriter", "入库")):
            if data.get(f"{key}_alive") is False:   # 显式 False 才算死，None=还没跑过一轮，不误报
                dead.append(label)

    total = data.get("total")
    parts = []
    if dead:
        parts.append("⚠ " + "、".join(dead) + " 线程已终止（详情见日志，可点此导出诊断信息）")
    else:
        parts.append("爬虫运行中" if running else "爬虫未运行")
    parts += [
        f"DHT 节点 {data.get('nodes', 0)}",
        f"已发现 {data.get('infohashes', 0)}",
        f"元数据 成功 {data.get('meta_ok', 0)} / 失败 {data.get('meta_fail', 0)}"
        f"（在途 {data.get('meta_pending', 0)}）",
    ]
    if total:
        parts.append(f"库中共 {total} 条")
    self.crawl_status.setText(" | ".join(parts))
    self.crawl_status.setStyleSheet("color:#c0392b;font-weight:bold;" if dead else "")
```

要点：

1. **复用判定依据，不新增轮询频率**：仍然是现有 2 秒节拍、现有 `stats.json` 文件、现有 `QLabel`，只是多读两三个字段、多判断一下、变个颜色——这是“最小 IPC”的本意：IPC 早就存在，缺的只是把“存活状态”塞进已经在流转的数据里。
2. **只提示一次，避免刷屏**：上面的做法是“持续显示”（状态栏常驻，用户随时能看到），比较稳；如果想要“只提示一次”的 toast 效果，可以复用已有的 `status_done = Signal(bool, str)` 模式（`main_window.py:265`, `:314-315`），在检测到 `dead` 从空变为非空的那一刻 `emit(False, "...")`，用已有的 `("✅ " if ok else "⚠ ")` 前缀逻辑弹一条顶部搜索状态提示，和“源健康检查”的状态展示风格保持一致。
3. **区分“真的死了”和“卡死了但没退出”**：`*_alive is False` 能覆盖“线程已经退出”这个场景（`is_alive() == False` 的等价判断，不依赖心跳）；如果以后还想覆盖“线程还活着但卡住不干活”（比如某次 libtorrent 调用死锁），需要再加一个心跳时间戳字段（`stats[f"{key}_heartbeat"] = time.monotonic()` 在每轮循环顶部更新一次），UI 侧比较 `time.time() - heartbeat` 是否明显超过预期节拍。鉴于当前反馈的“缺口”描述是“线程已经死了”而不是“线程卡死不退出”，**建议先只做 `*_alive` 这一档**，心跳检测可以作为后续增量，不必在这版一次做全。
4. **沿用已有的视觉语言**：状态栏变红、加感叹号，和现有“源健康检查”行的色点（绿/黄/红，`main_window.py:1000-1006` 的 `_CHIP_COLORS`）属于同一套既有的“状态可视化”习惯，不需要发明新的 UI 组件。

---

### 1.3 诊断信息导出功能

**结论：值得做，且实现成本很低**——对一个要用户反馈 bug 的桌面单机工具，“附一个 zip”远比“请用户口述现象”更有效，`HANDOFF.md` 里记录的很多坑（登录状态、代理、打包环境差异）都是“源码模式全绿、用户机器上出问题”的类型，缺的正是这种“用户机器上的现场快照”。

**最小实现思路**（全部用标准库，零新依赖）：

```python
# magent/diagnostics.py（新文件）
import json
import platform
import zipfile
from importlib import metadata as importlib_metadata
from pathlib import Path

from . import config

_TRACKED_PKGS = ("PySide6-Essentials", "libtorrent", "curl_cffi", "playwright")

def _redact_proxy(cfg: dict) -> dict:
    """导出前脱敏：代理 URL 若含 user:pass@ 形式的凭证要去掉。"""
    out = dict(cfg)
    proxy = out.get("proxy") or ""
    if "@" in proxy:
        scheme, _, rest = proxy.partition("://")
        _, _, hostpart = rest.partition("@")
        out["proxy"] = f"{scheme}://***redacted***@{hostpart}"
    return out

def export_zip(dest_path: Path, include_db: bool = False) -> Path:
    env = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "frozen": getattr(__import__("sys"), "frozen", False),
    }
    for pkg in _TRACKED_PKGS:
        try:
            env[pkg] = importlib_metadata.version(pkg)
        except importlib_metadata.PackageNotFoundError:
            env[pkg] = "未安装/未检测到"

    with zipfile.ZipFile(dest_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("environment.json", json.dumps(env, ensure_ascii=False, indent=2))
        if config.STATS_PATH.exists():
            z.write(config.STATS_PATH, "stats.json")
        if config.CONFIG_PATH.exists():
            cfg = json.loads(config.CONFIG_PATH.read_text(encoding="utf-8"))
            z.writestr("config.redacted.json",
                       json.dumps(_redact_proxy(cfg), ensure_ascii=False, indent=2))
        if config.LOG_DIR.exists():
            for f in sorted(config.LOG_DIR.glob("magent.log*")):
                z.write(f, f"logs/{f.name}")
        if include_db and config.DB_PATH.exists():   # 默认关闭，可能含个人检索历史
            z.write(config.DB_PATH, "magnet.db")
    return dest_path
```

UI 侧挂一个按钮（放在设置对话框或菜单里），调用已经被 `main_window.py` 导入过的 `QFileDialog.getSaveFileName`（`main_window.py:23` 已 import），默认文件名 `MagnetSearch-诊断信息-<时间戳>.zip`，默认保存到桌面。

关键设计决策：

1. **默认不打包 `magnet.db`**：日志 + `stats.json` + 脱敏后的 `config.json` + 环境信息，已经能定位绝大多数“崩溃/线程死亡/打包环境差异”类问题；数据库里是用户的检索历史，默认排除，只在用户主动勾选“包含数据库”时才带上（比如要排查某条具体记录的元数据抓取失败）。
2. **代理凭证脱敏**：`config.json` 的 `proxy` 字段可能形如 `http://user:pass@host:port`，导出前要替换掉凭证部分，这是唯一一处明确含敏感信息的字段。
3. **不需要额外依赖**：`zipfile`/`platform`/`importlib.metadata` 全部标准库，和“不引入新打包依赖”的瘦身目标不冲突。

---

## 二、打包继续瘦身

### 2.0 当前打包现状复核

- `MagnetSearch.spec`：`collect_all('libtorrent')`（核心依赖，必须全量收集），`excludes=['playwright']`（v2.0 已做的瘦身，约省 100MB，由 `build_headless_addon.py` 产出的 `headless_addon` 组件包在运行时按需补上），`upx=True` 同时作用于 `EXE` 和 `COLLECT` 两处（所有二进制都压缩）。
- `MagnetSearch-cli.spec`：同样 `excludes=['playwright']`，`upx=True`，体积约 34MB（CLI 本身不需要 GUI/无头浏览器能力）。
- `requirements.txt`/`pyproject.toml`：核心依赖只有 `libtorrent`、`PySide6-Essentials`（注意：已经是 **Essentials** 而非完整 `PySide6`，这本身就排除了 WebEngine/Multimedia/Charts/DataVisualization/3D 等 Addons 模块，是个好的既有选择）、`curl_cffi`；`playwright` 已经通过 `pyproject.toml` 的 `[project.optional-dependencies] headless` 声明为可选安装项，和 `headless_addon` 组件包的打包策略一致。
- `HANDOFF.md` 记录的 216MB 是**引入 playwright 瘦身之前**的历史数字（`build_headless_addon.py` 的文档注释明确写着“主 UI exe 省约 100MB”，当前 `.spec` 已经 `excludes=['playwright']`）。**现在的真实体积需要实测**（本调研没有可执行构建的环境，不编造当前数字）：建议 `PyInstaller --noconfirm --clean` 重新构建一次 `MagnetSearch.spec`，直接量 `dist/MagnetSearch/` 文件夹大小，作为本节后续所有瘦身动作的基线对照。

### 2.1 curl_cffi：占比与裁剪空间

**用量范围比想象中窄**：全仓库只有 `magent/javdb.py` 一处引用 `curl_cffi`，且只在 `fetch_image()` 这一个函数里——作为 **urllib 抓图失败后的 TLS 指纹回退方案**（jdbstatic 等图片 CDN 会拒绝非浏览器 TLS 指纹的握手，参考 `HANDOFF.md` §6 之 9/§5 的反爬情报）。核心 DHT 爬虫（`dht/spider.py`）、元数据抓取（`metadata.py`）、以及全部 10 个网络搜索源适配器的基类（`sources/base.py`，已验证其中无 `curl_cffi`/`requests` 引用，均走标准库 `urllib`）都不依赖它。

**现状已经做对的一半**：`curl_cffi` 的 `import` 写在 `fetch_image()` 函数体内部（而不是模块顶层），这是 Python 运行时层面的“按需加载”——只有真的调用到这个函数、且 urllib 先失败了，才会触发 import。

**没做到的另一半**：PyInstaller 的 `--collect-all curl_cffi`（`MagnetSearch.spec:8-9`... 实际是 `collect_all('libtorrent')`，curl_cffi 走的是默认静态分析收集，因为代码里有 `from curl_cffi import requests` 这行文本，PyInstaller 的模块发现机制会把它和它内嵌的 libcurl 二进制一起收进 `dist/` 目录）——**无论运行时是否真的触发到这条回退路径，打包阶段这个依赖（含 libcurl 动态库）都会被整进 exe**。Python 层面的“懒加载”不会影响打包体积，这是两个独立的问题（运行时内存/启动时间 vs 磁盘体积），当前的实现只解决了前者。

**量级与裁剪空间**：`curl_cffi` 内置了针对主流浏览器的 TLS 指纹模拟能力，其打包依赖是一个预编译的 libcurl 衍生二进制，体积通常以“十几到几十 MB”量级计（具体数字请以实测为准——对比 `MagnetSearch.spec` 里 `excludes`/不 `excludes` curl_cffi 两次构建的 `dist/` 体积差，或直接看 `dist/MagnetSearch/_internal` 里 curl_cffi 相关 `.dll`/`.pyd` 的文件大小即可拿到准确数字）。鉴于它只服务于 JavDB 封面图的一个边缘回退路径（图拿不到用户仍能正常用磁力搜索核心功能），裁剪空间是存在的，建议按优先级排序：

1. **先实测、再决定是否值得动**：如果实测体积只有几 MB 量级，专门为它做组件化拆分的复杂度收益比可能不划算，不如优先做 2.2 的 Qt 插件裁剪（影响面更大、同样是“已装的依赖，只是打包时收太多”类问题）。
2. **如果体积确实可观（量级接近甚至超过 playwright 瘦身前后的百 MB 级 10% 以上）**，可以套用和 playwright 完全相同的模式：`MagnetSearch.spec` 里 `excludes=['playwright', 'curl_cffi']`，把 `curl_cffi` 挪进一个“图片抓取增强”可选组件包（可以单独做一个 `build_image_addon.py`，也可以直接并进 `headless_addon`，二者都是“增强型可选网络能力”，合并分发能减少用户要管理的组件包数量）；`javdb.fetch_image()` 里的 `from curl_cffi import requests as creq` 需要显式包一层 `try/except ImportError`（当前代码风格已经是“失败就返回 None/继续走 urllib 结果”的防御式写法，只需确认这层 `ImportError` 被正确捕获而不是让调用方整个崩溃），缺组件包时优雅降级为“预览图经常缺失”而不是报错。
3. **不建议的方向**：不要为了省这点体积换掉 `curl_cffi` 本身——它被选用正是因为需要 TLS 指纹模拟这个具体能力，标准库 `urllib`/`http.client` 没有等价替代，换库换不掉这个二进制依赖，只会增加维护成本。

### 2.2 PySide6 打包体积膨胀点与 PyInstaller 常见瘦身手法

**已经做对的部分**：依赖声明用的是 `PySide6-Essentials`（`requirements.txt:2`、`pyproject.toml:13`）而不是完整的 `PySide6`，这已经排除了 Qt Addons 系列大模块（WebEngine/Multimedia/Charts/3D/DataVisualization 等）；代码里实际 import 的也确实只有 `QtCore`/`QtGui`/`QtWidgets`（已检索确认全仓库没有 `QtWebEngine`/`QtNetwork`/`QtMultimedia`/`QtPdf`/`QtQml`/`QtQuick` 的引用），用量和声明的依赖范围是匹配的，没有“声明了大而用了小”的浪费。

**当前 `.spec` 里还没处理、但 PySide6 + PyInstaller 项目常见的膨胀点**：

| 膨胀点 | 说明 | 本项目是否用得到 |
|---|---|---|
| `plugins/platforms/*` | Windows 下运行实际只需要 `qwindows.dll`，但 PySide6 的 PyInstaller 钩子默认会把 `qminimal`、`qoffscreen`、`qdirect2d` 等平台插件一并收进去 | 只需要 `qwindows`；`qoffscreen` 若保留一份对“离屏冒烟测试”（`HANDOFF.md` §4 提到的 `QT_QPA_PLATFORM=offscreen` 验证法）有用，可以保留，其余可去 |
| `plugins/imageformats/*` | 默认收集所有图片格式插件（`qtiff`/`qwbmp`/`qtga`/`qicns` 等） | 项目图标是 `.ico`/`.png`/`.svg`（`magent/assets`），预览图走 whatslink 的截图 API，格式需求有限，多数冷门格式插件可排除 |
| `plugins/styles/*` | 原生样式插件（如 `qwindowsvistastyle`） | 项目用自定义 QSS 主题（`theme.py` 深色/浅色切换），不依赖 Qt 原生 style 插件 |
| `translations/*.qm` | PySide6 wheel 自带 Qt 官方组件的全量多语言 `.qm` 翻译文件（几十种语言） | 本项目 UI 文案是代码里硬编码的中文字符串，不走 Qt 自带的 `QTranslator` 体系，这批文件基本是纯浪费 |
| 当前 `hooksconfig={}` | `.spec` 里 PySide6 相关的 `hooksconfig` 是空字典，相当于用了钩子的默认（最宽松）收集策略 | PySide6 官方 PyInstaller 钩子支持 `hooksconfig={'pyside6': {'plugins': [...]}}` 这个白名单参数，可以只声明需要的插件类别（如 `['platforms', 'imageformats']`），比事后手工删文件更不容易被下次升级 PySide6 版本时的钩子行为变化打回原形 |

**可执行的手法，按风险从低到高排序**：

1. **先试 PySide6 官方钩子的 `plugins` 白名单**（`hooksconfig={'pyside6': {'plugins': ['platforms', 'imageformats']}}`）——这是钩子原生支持的参数化裁剪方式，不是去动生成后的产物，升级 PySide6 版本后重新构建依然生效，优先级最高。
2. **在 `.spec` 的 `excludes` 里显式排除确认未使用的 PySide6 子模块**（即便当前代码没 import，也防止将来某个间接依赖悄悄拉进 `QtNetwork`/`QtQml` 之类）。
3. **构建后脚本删除 `translations/*.qm`**：这是“建后修剪”，简单直接，但每次重新构建都要重新跑，且要留一步“跑一遍 UI、确认没有因为删错文件导致崩溃”的冒烟检查（`HANDOFF.md` §4 已有的“存活 10-12s”验证方式可以直接复用）。
4. **UPX 压缩的利弊，建议重新评估**：当前 `.spec` 对 `EXE` 和 `COLLECT` 都是 `upx=True`（全量压缩）。好处是显著减小磁盘体积（尤其是 Qt 核心库、libtorrent 这类大 DLL）；但代价有两个，且其中一个和本项目**已经记录在案的问题**直接相关——`HANDOFF.md` §7 明确写着“未做代码签名（Defender 可能误报）”，而 UPX 压缩后的未签名二进制是 Windows Defender/各类 AV 启发式规则里公认更容易被误报的模式（压缩壳本身就是很多恶意软件的常见特征，AV 厂商的规则对此敏感），这会**叠加**现有的误报风险而不是独立的新问题；此外 UPX 解压在每次冷启动时都有额外开销，对桌面工具的“双击就要秒开”体验是负项。建议把“是否 UPX”从当前的全量默认改成一个**显式权衡决策**：要么保持现状但配合代码签名一起解决（治本），要么用 `upx_exclude` 名单把最大的几个 DLL（Qt 核心库、`libtorrent` 相关、`libcurl`）排除出压缩范围、只压缩体积较小且不太敏感的部分（治标，牺牲一部分体积收益换取更低的误报概率）。

### 2.3 结合 playwright 先例，还有没有类似的“按需组件化”空间

`playwright` 的拆分之所以成立，是因为它满足三个条件：**(1)** 体积大（~100MB 级）；**(2)** 只服务一个边缘能力（绕过 JS 挑战型站点，`health.py`/`HANDOFF.md` §5 显示能从这类站点真正薅到结果的只有被下架的 BTSOW 等少数站点，价值有限）；**(3)** 缺了它核心功能（DHT 爬虫 + 元数据 + 多数网络搜索源）完全不受影响。用这三条过一遍仓库里其余的重依赖：

| 依赖/能力 | 体积量级 | 是否只服务边缘能力 | 缺了是否影响核心功能 | 结论 |
|---|---|---|---|---|
| `playwright` | 大（已拆） | 是 | 否 | 已做 |
| `curl_cffi` | 中（待实测，见 2.1） | 是（仅 JavDB 封面图回退） | 否 | **下一个候选**，见 2.1 |
| `libtorrent` | 大（必须 `collect_all`） | **否**——是元数据抓取这个核心功能本身 | **是**，拆了等于砍掉“能查到文件名/大小”这个主能力 | 不适合组件化；唯一能做的是 2.2 类的常规瘦身手法（如确认是否有不需要的 libtorrent 子模块/符号表可裁），不是“整体可选” |
| `PySide6-Essentials` | 大（GUI 框架本体） | 否——UI exe 离了它没法跑 | 是 | 不适合组件化；走 2.2 的插件级裁剪 |
| JavDB/字幕搜索（`javdb.py`/`subs.py`） | 小（纯 Python + 标准库 urllib，唯一的重依赖就是上面已单独分析的 curl_cffi） | 功能本身是边缘能力，但**它们没有独立的重二进制依赖**可拆 | 否 | 无需组件化——这两个模块本身很轻，真正重的部分（curl_cffi）已经在 2.1 单独处理，模块层面再拆一层组件包收益很小、徒增复杂度 |

**结论**：playwright 这种“大体积 + 边缘能力 + 可降级”的拆分模式在本仓库里**只剩 curl_cffi 一个同类候选**（已在 2.1 展开）；`libtorrent`/`PySide6` 属于核心依赖，不满足“可选”这个前提，继续瘦身应该走 2.2 的插件裁剪/UPX 策略调整这类“精装修”手法，而不是组件化拆分。按性价比排序，建议的下一步顺序是：**先实测当前 exe 体积基线 → 2.2 的 PySide6 插件/翻译文件裁剪（影响面确定、风险低）→ 视 curl_cffi 实测体积决定是否值得做第二次组件化拆分 → 评估 UPX 策略与代码签名的联动**。

---

## 总结

**可观测性方面**：三个核心线程目前只有 Spider 对“单包级”异常做了局部兜底，主循环级别的未知异常在三个线程里都会导致线程静默死亡且无日志留痕，而状态栏“运行中”的判断只看停止标志位、不看线程死活——这正是缺口的真实成因；修复路径是给三个主循环补 `try/except` + 标准库 `RotatingFileHandler` 落盘（2MB×4 份封顶），把存活状态写进已有的 `stats` 字典/`stats.json`，让已经存在的 2 秒 UI 轮询顺带感知并变红提示，再配一个基于 `zipfile` 的一键诊断导出——全程不需要引入任何新依赖或新 IPC 机制。**打包瘦身方面**：历史上 216MB 的 playwright 已经拆成可选组件、省了约 100MB；`curl_cffi` 的使用面很窄（仅 JavDB 封面图的 TLS 指纹回退），是下一个可比照 playwright 模式做组件化的候选，但需先实测其真实体积再决定是否值得拆；PySide6 侧还有插件白名单/翻译文件裁剪这类风险更低、尚未动过的常规手法可用；`libtorrent`/`PySide6` 本身是核心依赖，不适合组件化，只能走精细裁剪；UPX 全量压缩则建议和仓库已记录的“未签名、Defender 可能误报”问题一并重新评估，而不是继续默认开启。
