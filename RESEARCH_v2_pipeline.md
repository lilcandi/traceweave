# v2.0 架构调研：Pipeline 是否值得拆多进程

> 说明：本次调研基于 CPython 官方文档记载的 GIL/C 扩展释放语义、`multiprocessing` 官方文档中关于 Windows `spawn` 的已知限制、以及业界长期稳定的 supervisor 模式惯例，并结合对本仓库 `TECH_DESIGN.md`、`magent/pipeline.py`、`magent/ui/main_window.py`、`HANDOFF.md` 的实际代码/历史记录阅读得出；本环境没有可用的实时联网搜索工具，未引用外部链接，结论建立在这些长期稳定、不随时间漂移的技术事实之上。

## 0. 关键前置发现（先纠偏一个文档与代码不一致的地方）

`TECH_DESIGN.md` 第 2 节写的是：

> UI 以子进程方式启动 `crawl`，崩溃互不影响；界面轮询 `data/stats.json`（2s）与 SQLite 获取实时状态。

但实际读 `magent/ui/main_window.py` 的 `toggle_crawler()`：

```python
self._pipeline = Pipeline(db_path=config.DB_PATH)
self._pipeline.start()
```

`Pipeline` 是**直接在 UI 进程内**用线程启动的，停止动作也只是另起一个 Python 线程去调 `stop_and_join()` 再用 Qt 信号切回主线程——**UI 进程和爬虫三线程目前是同一个进程**，并没有子进程隔离。也就是说：

- 文档描述的"崩溃互不影响"目前并不成立；
- 这个落差本身就是 v2.0 要面对的真问题之一：到底是把代码补齐到符合文档设想，还是把文档改成符合代码现状。

下面的分析会回到这一点。

---

## 1. GIL 对当前 I/O 密集型三线程模型的真实影响

### 1.1 三个线程到底在等什么

| 线程 | 核心耗时点 | 性质 |
|---|---|---|
| Spider（T1） | 阻塞 `socket` 收发 + `select` 超时等待 + KRPC bencode 编解码 | 系统调用为主，纯 Python 计算占比很小 |
| MetadataWorker（T2） | libtorrent `session.pop_alerts()` 轮询、`add_torrent`/`remove_torrent` | 绝大部分落在 libtorrent 的 C++ 扩展内部 |
| DbWriter（T3） | `sqlite3.executemany()` 批量写入 | SQLite C 扩展执行 SQL 的过程 |

CPython 的 C 扩展对"会阻塞"的调用普遍遵循 `Py_BEGIN_ALLOW_THREADS` / `Py_END_ALLOW_THREADS` 惯例：

- `socket` 模块的阻塞 `recv`/`send`/`select` 在系统调用期间会释放 GIL（这是 CPython 标准库长期如此的行为，不是本项目特有的优化）；
- `sqlite3` 模块在执行语句时同样会释放 GIL（除非是极短的纯内存操作，耗时可忽略）；
- libtorrent 的 pybind11 绑定对长耗时的 C++ 调用通常也会在内部释放 GIL，真正持锁的时间是 Python 胶水代码本身（取 alert、字段转换、入库前的字符串处理），这部分 CPU 开销很小。

换句话说：**这三个线程绝大多数时间根本不持有 GIL**，彼此之间几乎不存在"抢锁"的场景。GIL 争用造成的典型问题（CPU 密集型多线程互相抢占、上下文切换开销）在这个系统里基本不存在。

### 1.2 唯一的真实风险点，且离阈值很远

如果说有什么地方理论上可能被 GIL 拖累，是 `bencode.py`——这是自研、零依赖的纯 Python 编解码器，真正占用 CPU 执行字节码。但：

- 当前限速 `out_pps` 默认 150 包/秒（上限配置 2000）；
- 即使跑满 2000 pps，纯 Python bencode 编解码单个 DHT 包（通常几十到几百字节）的开销是微秒级，换算下来单核 CPU 占用率远达不到会被 GIL 调度开销拖累的量级。

这个瓶颈即便出现，本质也是**单核算力瓶颈**，而不是**多线程间的 GIL 争用瓶颈**——拆多进程并不会让单次 bencode 解码变快，除非真的要做并行解码（当前架构完全没到需要这一步的流量级别）。

### 1.3 结论

对这套"网络 I/O + DB 写入 + C 扩展调用"为主的管线，GIL 造成的性能损耗**可以视为接近 0**。为了绕开 GIL 而做多进程改造，在这个项目里**缺乏真实的性能收益支撑**。真正可能驱动多进程化的理由不是性能，而是下一节会讲的**故障隔离**。

---

## 2. 如果要拆多进程：IPC 方案怎么选（含 Windows + PyInstaller 的坑）

### 2.1 各方案速览

| 方案 | 适合场景 | Windows + PyInstaller 打包下的坑 |
|---|---|---|
| `multiprocessing.Queue` | 跨进程传递 Python 对象，量不大不频繁 | Windows 用 `spawn` 而非 `fork`：子进程会重新 import 整个模块树、重新跑一遍顶层代码；冻结的 exe **必须**在入口显式调用 `multiprocessing.freeze_support()`，否则打包后会出现"无限递归拉起子进程/子进程立刻崩溃"的经典问题；队列传输基于 pickle，libtorrent session 这类带 C++ 句柄的对象不可跨进程传递 |
| 共享内存（`multiprocessing.shared_memory` / `Value`/`Array`） | 定长数值型计数器、高频读写的小块结构化数据 | 仅适合简单数值布局，本项目状态已经落 `stats.json`/SQLite，没有重新设计共享内存同步的必要；历史上在 Windows 下异常退出时的资源清理（resource tracker）有已知的边缘问题，进程非正常退出容易残留警告 |
| 命名管道 / 匿名 Pipe | 需要低延迟双向字节流 | Windows 命名管道 API 和 POSIX FIFO 不是一套东西，想跨平台通常要么上 `pywin32`、要么上 `asyncio` 的 Proactor 实现——而 `TECH_DESIGN.md` 已经明确记录了"刻意不用 asyncio"的教训（Windows Proactor 下 timer 会被 I/O 完成事件提前唤醒，限速失效），再引入管道容易和这个既有决策打架 |
| `pyzmq` | 需要 pub/sub、req/rep 等灵活消息模式，分布式场景 | 带 C 扩展二进制依赖，PyInstaller 打包 zmq 经常出现"找不到 `libzmq.pyd`/平台相关二进制未被正确收集"，需要手工加 `--hidden-import`/`--collect-binaries`；从仓库历史看（`HANDOFF.md` 多次记录"源码模式全绿、一打包就废"），**打包脆弱性本身就是这个项目反复踩过的坑**，再叠加 zmq 这种原生依赖是火上浇油 |

### 2.2 本项目的推荐选择：不新增 IPC，复用已有的"DB 即队列"

`TECH_DESIGN.md` 原本的设计点 1 已经给出了答案——"爬虫发现 infohash 直接落库……进程崩溃不丢数据，无需额外消息中间件"。这个思路可以原样套用到跨进程场景：

- **数据平面**：子进程里的 `MetadataWorker` 不需要和主进程之间传输业务数据，它直接连同一个 SQLite（WAL 模式），自己轮询 `metadata_at IS NULL`，处理完写回——这条路径完全不需要 `multiprocessing.Queue`/共享内存/pyzmq。
- **控制平面**（启动/停止/心跳，这才是真正需要"进程间说话"的地方）：量很小、频率很低，用现有的文件轮询机制就够——复用/扩展 `stats.json` 同款思路，加一个 `control.json`（`should_stop`/`heartbeat_at` 字段），双方轮询读写即可。不需要为了几个布尔标志引入任何 IPC 库。

这样选型的好处：**不触碰 Windows `spawn` 语义里最麻烦的部分**（不传递复杂对象、不需要 `freeze_support` 之外的额外适配），也**不新增任何打包依赖**。

---

## 3. 崩溃隔离与 supervisor 模式：轻量实践

工业界对"进程会崩，崩了就重启，而不是想办法让它不崩"的思路（Erlang/OTP 的 supervisor tree 思想）可以用几十行标准库代码落地，完全不需要 Celery/Ray 这类面向分布式任务队列/计算集群的重框架——那些框架解决的是**任务调度和水平扩展**问题，而这里要解决的是**单机单个子进程的存活监控**问题，量级完全不对等。

### 3.1 最小可行 supervisor 模式

```python
# 伪代码骨架，仅标准库 subprocess + threading + time
class Watchdog:
    def __init__(self, cmd, max_restarts=3, window=300, backoff=(1, 2, 4, 8, 16, 30)):
        ...

    def _run_loop(self):
        restarts = []
        backoff_idx = 0
        while not self.stop_requested:
            proc = subprocess.Popen(self.cmd, ...)
            self._pipe_logs(proc)              # 后台线程读 stdout/stderr 落日志
            code = proc.wait()
            if self.stop_requested:
                break
            now = time.monotonic()
            restarts = [t for t in restarts if now - t < self.window]
            restarts.append(now)
            if len(restarts) > self.max_restarts:
                self._report_fatal("子进程反复崩溃，已停止自动重启")
                break
            time.sleep(self.backoff[min(backoff_idx, len(self.backoff)-1)])
            backoff_idx += 1
```

要点：

1. **退出码/异常退出判断 + 指数退避重启**——避免崩溃循环把 CPU/日志打爆。
2. **熔断**——短时间窗口内重启次数超过阈值就停止自动重启，把"异常"状态写进 UI 能看到的地方（直接扩展 `stats.json` 加一个字段即可），而不是无限重启掩盖问题。
3. **心跳检测，覆盖"假死"而非只覆盖"崩溃"**——子进程定期更新 `heartbeat_at`，父进程发现心跳超时但进程仍存活（典型如原生扩展死锁），主动 `terminate()` 后按同一套重启逻辑处理。单纯监控 exit code 覆盖不到卡死不退出的场景。

这套模式在 Windows 下用 `subprocess.Popen` + 轮询即可，不依赖任何 Unix-only 的信号语义，也不需要 supervisord/circus 这类通常面向 Linux 服务器部署的进程管理器（它们假设有一个常驻的管理服务，这和"Windows 桌面单机工具"的形态本身就不匹配）。

---

## 4. 结合本项目现状的建议

### 4.1 现状总结

- 三线程模型已经稳定运行多个里程碑，测试数量一路从 152 → 162 → 172 → 177 全绿，且 `HANDOFF.md` 记录的历史问题几乎全部集中在**打包/发行**（源码模式全绿、打包就废）和**功能正确性**（JavDB 登录、导出列错位等），**没有一条是线程模型本身导致的性能或稳定性问题**。
- 这是纯本地单机工具，`out_pps` 限速 150（上限 2000），不存在分布式/多租户/高并发场景去放大 GIL 争用。
- 第 0 节发现的落差：UI 实际上和爬虫三线程同进程运行，真正没被托底的风险是 **libtorrent 原生扩展一旦发生原生层崩溃（segfault 级别，不是 Python 异常）会直接拖垮整个 UI 进程**——这是 Python 线程边界管不住的，try/except 也拦不住，唯一能挡住它的是操作系统进程边界。

### 4.2 明确建议：这次 v2.0 **不值得**为"性能"做多进程改造，但"故障隔离"这个诉求本身是成立的，只是范围要收窄

**不要做的理由（针对"为吞吐/性能拆多进程"）：**

- 第 1 节已证明 GIL 在当前负载下的损耗接近 0，拆进程换不来可感知的吞吐或延迟提升；
- 改造成本不低：IPC 选型踩坑验证、Windows `spawn`/`freeze_support` 适配、supervisor 实现、打包回归、以及最重要的——**涉及 SQLite 双连接并发的新回归测试**（仓库自己的教训 `HANDOFF.md` §11 明确写过"不要在看真实用户库之前相信测试全绿"，schema/连接方式的改动必须补老库迁移测试）；
- 投入产出比在"172+ 测试全绿、纯本地单机工具"这个现状下不成立。

**值得做、但要收窄范围的部分（针对"故障隔离"）：**

如果 M3 真正想解决的是"libtorrent 原生崩溃不该拖垮整个 UI"这个具体故障模式，最小可行路径是：

1. **只拆 `MetadataWorker` 一个线程进子进程**，Spider 和 DbWriter 留在原进程——它们是纯 Python + 标准库，原生崩溃风险几乎为零，拆出去的复杂度/收益比很差，没必要陪绑。
2. **数据通道复用现有"DB 即队列"设计**：子进程内 `MetadataWorker` 直接连同一个 WAL 模式 SQLite 自行轮询取活、写回，不新增 `multiprocessing.Queue`/共享内存/pyzmq。
3. **控制通道用文件轮询**：扩展一份 `control.json`（`should_stop`、`heartbeat_at`），复用已有的 2 秒轮询节奏，不新增 IPC 库依赖。
4. **父进程（现有 `Pipeline` 类）新增 watchdog 职责**：用 `subprocess.Popen` 拉起一个新的 CLI 子命令（复用 `magent/cli.py` 框架，例如 `python -m magent metadata-worker`），按第 3 节的最小 supervisor 模式监控退出码 + 心跳，异常退出退避重启，连续失败熔断并把状态写进 `stats.json` 供 UI 展示。
5. **用独立脚本入口 + `subprocess.Popen` 而非 `multiprocessing.Process`**：对打包场景更友好——避免了 `multiprocessing` 在 PyInstaller 冻结环境下的 `spawn`/`__main__` 重入心智负担，调试和日志也更直观。仍需在主程序入口保留 `freeze_support()` 作为保险。
6. **动手前必须先补"老库迁移"回归测试**（呼应仓库自己记录的教训），验证双 SQLite 连接在 WAL 模式下的并发行为对已有真实用户库无副作用。

### 4.3 如果这次 v2.0 精力有限，不打算做上面的最小改造，替代的轻量优化方向

1. **先把文档和代码对齐**：`TECH_DESIGN.md` 里"UI 以子进程方式启动 crawl，崩溃互不影响"这句话目前不成立，要么按 4.2 做最小实现让它成真，要么直接改文档描述为"UI 内线程启动，M3 视情况评估子进程隔离"，避免继续误导后续维护者。
2. **优先级可能更高的 M3 既定项**：IPv6 compact node 支持——这是文档里明确列的 M3 项，和进程模型无关，直接影响爬虫覆盖率，性价比大概率高于进程改造。
3. **打包相关的历史坑**：`HANDOFF.md` 显示打包环节（PyInstaller + Inno Setup）才是这个项目反复暴雷的地方，比进程架构更值得把测试/调研时间投进去。
4. **低成本的可观测性补丁**：当前 `MetadataWorker`/Spider 线程一旦抛出未捕获异常，线程会静默退出、只打印到 stderr，UI 并不知道"爬虫其实已经死了一个线程但状态栏还显示运行中"。给三个线程的主循环包一层 `try/except` + 日志落盘 + 失败计数写入 `stats.json`，工作量远小于拆进程，却能直接补上现有的可观测性缺口，并且是将来万一要做 4.2 方案时天然需要的前置能力。

---

## 结论

对当前这套 I/O 密集型三线程管线，GIL 造成的性能损耗可以忽略，**单纯为了性能去做多进程改造不值得**；真正站得住脚的理由是 libtorrent 原生扩展崩溃可能拖垮整个 UI 进程，但即便如此也只建议把 `MetadataWorker` 一个组件拆出去、复用现成的"DB 即队列"方案做数据通道、用文件轮询做控制通道外加几十行 supervisor 代码做重启监督，而不是引入 `multiprocessing.Queue`/共享内存/pyzmq 这类重 IPC；如果 v2.0 精力有限，更推荐先把代码与文档的隔离描述对齐、把时间投向 IPv6 支持和打包稳定性这两个已被历史证明更容易出问题的地方。
