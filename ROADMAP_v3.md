# 蛛丝马迹 / TraceWeave — v3.0 立项与实施计划

> 本项目原为 MagnetSearch（磁力搜索聚合器），v2.0 已完成打包瘦身、搜索增强、内置下载器、自动代理、DHT 持久化与 BEP-51 主动采样。
> v3.0 起重新定位为 **"互联网的蜘蛛网"**：广泛、深度、多维度地搜索与挖掘资料、信息、网站、磁力链接等，未来不止于磁力搜索。
>
> 本计划整合四份调研：`RESEARCH_v3_naming_brand.md`、`RESEARCH_v3_opensource_readiness.md`、`RESEARCH_v3_architecture.md`、`RESEARCH_v3_ui_features.md`。

## 0. 品牌与基础决策

- **中文名**：蛛丝马迹
- **英文名（品牌展示名）**：**TraceWeave**（`trace` 踪迹 + `weave` 编织；GitHub/PyPI 有同名占用但可作为品牌名使用，工程包名/仓库用 `traceweave-app`、`traceweave-desktop` 等命名空间规避）
- **主 tagline**：沿蛛丝马迹，织出互联网全貌。/ Weave the web. Trace every clue.
- **副 tagline**：不只搜索，更会追踪、关联与挖掘。/ Beyond search: trace, connect, uncover.
- **代码包名**：`magent` 在 v3.0 保持不变（物理改名/DB 迁移风险大于收益，留后续）
- **版本号**：`pyproject.toml` 从 0.1.0 升至 **3.0.0**
- **许可证**：推荐 **AGPL-3.0**（若用户坚持更宽松可改 MIT，但需接受网络服务可闭源复用）
- **仓库**：GitHub `lhr0820/traceweave` 当前可用；开源前必须处理 git 历史作者邮箱（见 §5）

## 1. 架构升级策略：只增不删 + 双写兼容

核心原则（来自 `RESEARCH_v3_architecture.md`）：
1. **不推倒重来**：新增通用 `resource` 表、`ResourceSource` 接口作为叠加层；老 `torrent` 表、16 个适配器、UI 现有搜索/收藏/下载全程可用。
2. **双写期**：`upsert_dht/upsert_web/save_metadata/upsert_magnet` 先写老 `torrent`（老代码零回归），同一事务再写 `resource` 影子行；`Storage.search()` 仍查老表，新增 `search_resources()` 查新表。
3. **回滚预案**：删掉所有 `resource*` 新表即可回到 v2 状态；老表始终是真相源。
4. **kind 开放集合**：`magnet / ed2k / web_page / article / subtitle / site / dht_node / query` 等，类型特有字段进 `metadata_json`。
5. **关联图谱**：SQLite 边表 `resource_edge(from, to, relation, ...)` 表达"出现在/同名变体/关联字幕/引用"，无需 Neo4j。

## 2. v3.0–v3.4 分阶段路线

### 阶段 0：品牌与文案重塑（1 天，纯文案）
- 窗口标题改「🕸 蛛丝马迹 · TraceWeave」；问候语改为产品化状态语；主题显示名改「夜网 / 昼网」；加"经典女仆问候"开关（默认关）
- README 重写顶部介绍、tagline、合规声明（来自合规报告草案）；版本号 3.0.0
- 验收：启动无"主人 ♡ / 磁力搜索引擎"字样（除开关主动打开）；测试全绿

### 阶段 1：全局搜索类型切换 + 统一结果骨架（2-3 天）
- 搜索框旁加类型下拉「全部 / 磁力 / 网页 / 文章 / 字幕 / 网站」；`ResourceSource` 接口与 `LegacyMagnetAdapter` 兼容层上线；UI `_web_search()` 调用新接口后立即转回老字段喂给现有渲染
- 验收：选"全部"时现有 16 个源行为不变；选"磁力"等价于旧版；新增一种非磁力 kind 的结果可显示

### 阶段 2：开源准备（与阶段 1 并行）
- LICENSE(AGPL-3.0)、README 重写、CONTRIBUTING.md、SECURITY.md、CODE_OF_CONDUCT.md
- .gitignore 补充：`browser_profile/`、`*.db`、`config.json`、`stats.json`、`headless_addon/`、`*.zip`、`.venv/` 等
- git 历史作者邮箱重写（用户自行执行 filter-repo，或保留 QQ 邮箱但告知风险）
- 脱敏：RESEARCH_v2_* 与 HANDOFF.md 中的本机路径/代理端口/个人邮箱（开源版移除这些内部文档或移入私有仓库）
- proxy_detect.py / downloader.py 增加用户确认机制（见 `RESEARCH_v3_opensource_readiness.md` §5）
- GitHub Actions CI 跑 pytest

### 阶段 3：P0 功能五件套（1-2 周）
1. **布尔搜索语法**：`AND/OR/NOT`、`-排除`、引号短语、`site:`/`type:` 字段；纯函数 `parse_query()` 编译为 FTS5 + 源 query 串，源不支持时降级
2. **搜索订阅/监控任务**：`watchlist` 表 + 挂现有 2 秒 QTimer 轮询，命中角标提示
3. **报告生成**：CSV/JSON/Markdown/HTML 导出，含查询表达式与来源可信度
4. **合规范围提示**：`.onion`/内网地址拦截 + 声明弹窗
5. **可信度排序**：`score_result()` 纯函数（多源佐证+做种数+近期发现-死站），结果表新增可信度列

### 阶段 4：P1 深度挖掘（2-3 周）
- 网页正文抓取与离线阅读（`articles.py` + QTextBrowser）
- 搜索历史时间线（伪时间线 QListWidget 先落地，避免 QtCharts 依赖）
- 自定义源规则包（类 BTSOU `ResourceLibrary.ryx`，纯 JSON 配置、禁止远程代码执行）

### 阶段 5：P2 差异化（按需）
- 资源关联图谱（`QGraphicsView` 径向布局）
- 可选 AI 摘要（用户自配 API / 本地 Ollama，不强制依赖）

## 3. 当前执行状态

- [x] 四份 v3 调研完成并落盘
- [ ] 阶段 0：品牌重塑（**下一步**）
- [ ] 阶段 1：搜索类型切换
- [ ] 阶段 2：开源准备
- [ ] 阶段 3-5：功能升级

## 4. 风险与取舍

- 不做"推倒重来"式重构——`RESEARCH_v3_architecture.md` 明确警告个人开发者维护的单机工具要避免"改了一半没收尾"
- 不绑定任何付费 API——AI 摘要等能力必须可选、用户自配、离线核心不受影响
- 不触碰暗网/内网——合规提示明确边界
- 不立即物理改名 `magent` 包/数据库文件——收益低、风险高；品牌改名只体现在产品名、UI、打包元数据
