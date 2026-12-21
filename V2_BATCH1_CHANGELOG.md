# v2.0 第一批改动清单（Batch 1）

> 本批次涵盖 `RESEARCH_v2_limitations_and_upgrade.md`「本次 2.0 就做」与
> `RESEARCH_v2_search_quality.md`「建议优先修」两份报告里确定的 9 项改动。
> 预览功能优化、内置下载器两项仍待用户给出方向，未纳入本批次。

## 改动清单

| # | 项 | 文件 | 说明 |
|---|---|---|---|
| 1 | K-2 | `magent/storage.py` `pending()` | `ORDER BY attempts, RANDOM()` 改为"轮转分桶 + 全量回退"：优先查当前轮转到的分桶（避免全表随机排序），候选总量不够 `limit` 时自动回退到不限分桶的全量扫描补齐，保证语义不变。 |
| 2 | K-1 | `magent/torrentfile.py`（新增）、`magent/ui/main_window.py` `import_file()` | 复用 `bencode.py` 直接解析 `.torrent` 文件（取 info 字典重编码 SHA1 得 infohash），导入对话框按 `.torrent` 扩展名自动分流，不走 DHT/libtorrent 流程。 |
| 3 | K-7 | `magent/ui/main_window.py` 筛选框 | `filter_edit.textChanged` 改接一个 200ms 单次触发的 `QTimer` 防抖，停止输入后才重新渲染。 |
| 4 | S-2 | `magent/ui/main_window.py` `do_search()`/`_update_status()` | 未配代理且"全部源"聚合里有源因此被排除时，状态栏主动提示"未配代理，N 个源未参与"。 |
| 5 | S-6 | `magent/sources/base.py`（新增 `need_proxy` 字段）、9 个通用源文件、`sources/__init__.py` `select()` | 给 apibay/0cili(zero_cili)/heimabo 标 `need_proxy=False`，nyaa/dmhy/bitsearch/solid/knaben/yts 标 `need_proxy=True`（依据 README 实测记录）；`select(ALL)` 在未配代理时自动排除 `need_proxy=True` 的源，用户仍可在下拉框单独选中。 |
| 6 | S-1 | `magent/sources/base.py`（新增网络异常标志位）、`main_window.py` `_call_bounded`/`_web_search`/`_on_search_done`/`_update_status` | 源内部 try/except 把连接失败/超时吞成 `[]` 时，通过线程本地标志位 + `_call_bounded` 的 `result_holder` 透传给调用方，状态栏区分"真实 0 结果"与"N 个源因网络不可达未搜到"。 |
| 7 | UI-3 | `main_window.py` `_restore_state`/`_save_state` | 筛选框文本纳入 `ui_state` 持久化，重启后恢复上次的筛选词。 |
| 8 | UI-4 | `main_window.py` `_on_row_selected` | 预览面板补充"类型"（ext）与"发现时间"两行，和结果表格列展示维度对齐。 |
| 9 | UI-1 | `main_window.py` `SettingsDialog` | 原扁平 `QFormLayout`（12 行重复"网络搜索源"标签）拆成「网络与代理」「DHT 引擎参数」「搜索源开关」「界面与行为」四个 Tab，源开关单独放进可滚动列表。 |

## 实现中发现并修复的 2 个真实回归（不是调研文档本身的方案错误，是落地实现时才暴露的边界问题）

1. **K-2 分桶方案的正确性缺陷**：候选总量较小时（比如库里总共才 3 条待抓取记录），单次调用只命中轮转到的 1 个桶，可能直接漏掉本该返回的记录，打破了"有多少待抓取就该返回多少（至多 limit 条）"的语义——被 `tests/test_storage.py::test_pending_queue_and_attempts` 测试捕获。
   **修复**：分桶查询结果不足 `limit` 时，自动回退到一次不限分桶的全量扫描补齐缺口。候选量大（优化本来要解决的场景）时第一次查询通常已经够用，这个回退分支基本不会触发；候选量小时退化成等价于老实现的行为，代价可忽略。
2. **K-7 防抖改动与测试的同步假设冲突**：筛选框改成异步防抖渲染后，`tests/test_ux_features.py::test_text_filter_include_exclude` 里"setText 后立即断言 model.rows"的写法不再成立（真实渲染要等 200ms 后定时器触发）——被该测试捕获。
   **修复**：测试里 `setText()` 后手动 `win._filter_timer.timeout.emit()` 一次，等价于"等够了防抖间隔"，不依赖真实等待时间，也验证了防抖定时器确实接到了正确的处理函数上。

## 测试与验证记录

- **语法检查**：对本批次涉及的全部 14 个文件执行 `python -m py_compile`，全部通过（`COMPILE_OK`）。
- **完整测试套件**：仓库自带 `tests/` 下 27 个测试文件，用系统 Python 3.12（`C:\Users\candi\AppData\Local\Programs\Python\Python312\python.exe`，已装 pytest 9.1.1）执行 `python -m pytest -q`：
  - 第一次运行：`2 failed, 175 passed`（即上面记录的两个真实回归）。
  - 修复后第二次运行：**`177 passed`，全部通过**。

## 给用户的实测步骤

1. 用常规方式启动程序（源码模式：`python -m magent.ui.main_window` 或项目原有的启动方式；打包模式：正常运行 exe）。
2. **K-1 .torrent 导入**：点"导入磁力文件…"，选一个 `.torrent` 文件（不再局限于 `.txt/.csv/.json`），应弹出"已导入种子「XXX」（N 个文件）"提示，且本地索引里能搜到这条记录。
3. **K-7 筛选防抖**：在"🔍 在结果中筛选"框里快速连续打字，应该感觉不到逐字卡顿（结果较多、勾选"合并同名资源"时最明显）。
4. **S-2 / S-6 代理提示**：不配置代理的情况下，用"🌐 全部源"搜索一个关键词，状态栏应提示类似"（未配代理，N 个源未参与：XXX）"，而不是像以前一样毫无提示地只是结果变少。
5. **S-1 网络不可达提示**：如果某个已启用的源在搜索过程中真的连接失败/超时（源内部吞掉了异常），状态栏应提示"（N 个源因网络不可达未搜到：XXX）"，与"失败"分开统计。
6. **UI-3 筛选词持久化**：在筛选框里输入一些内容，关闭程序再重新打开，筛选框应该还保留着上次的内容。
7. **UI-4 预览面板**：点选任意一条结果，右侧预览面板的"大小 | 来源 | 做种"那一行后面应该多出"类型"和"发现时间"。
8. **UI-1 设置分区**：打开"设置"，应该看到四个 Tab（网络与代理 / DHT 引擎参数 / 搜索源开关 / 界面与行为），而不是一长条表单；"搜索源开关"Tab 里的源列表应该是可滚动的，不再重复显示"网络搜索源"这个标签。
9. 整体跑一轮正常搜索 + 继续搜索 + 收藏 + 导出，确认没有新的报错或卡顿。

如果实测中发现任何一项和预期不符，或者有新的报错，请把具体现象告诉我，我再定点排查修复。
