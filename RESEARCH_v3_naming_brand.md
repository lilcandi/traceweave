# 蛛丝马迹 / 英文名品牌命名调研 v3

- 调研日期：2026-12-21
- 项目定位：中文名已定为「蛛丝马迹」；定位为「互联网的蜘蛛网」，支持广泛、深度、多维度地搜索、挖掘资料/信息/网站/磁力链接等；未来功能不限于磁力搜索。
- 结论先行：**品牌展示名建议采用 TraceWeave（蛛丝马迹）**；但需注意它在 GitHub/PyPI/域名上均已有占用，工程落地时应使用命名空间仓库与带后缀的 PyPI 发行包名。若要求「英文名、PyPI 包名、主域名三者完全一致且干净」，则建议改用 **SilkTrace**。

> 本文明确区分两类内容：**【查证到的事实】** 来自 GitHub API、PyPI JSON API、网页搜索与公开网页探测；**【推测/建议】** 是基于事实的命名判断和品牌落地建议。商标部分不是法律意见。

---

## 1. 候选名可用性核验

### 1.1 查证方法与口径

**【查证到的事实】**

- GitHub：使用 GitHub REST API `GET /search/repositories?q=<name> in:name&per_page=10` 查询（对部分候选追加认证查询）。`total_count` 是仓库名包含该词的搜索结果数，**不等于精确到小写的同名仓库数**；表中同时给出了抽查到的精确小写同名仓库示例。
- PyPI：使用 `https://pypi.org/pypi/<name>/json` 查询；HTTP 200 表示包名已存在，404 表示当前未占用。
- 域名：通过 DNS 解析与 HTTPS 访问探测，并用 RDAP 查询 `.com` 注册时间；DNS/HTTPS 探测**不是权威注册查询**，页面可访问通常意味着已被使用，但不能覆盖所有注册/停放状态。
- 商标：仅做了公开网页搜索与可访问商标库检索；USPTO/Justia 等官方或专业库未能完整直接查询，因此不能给出法律层面的“可注册”结论。

### 1.2 候选汇总表

| 候选名 | GitHub 占用情况（查证到的事实） | PyPI 占用情况（查证到的事实） | 域名/冲突探测（查证到的事实） | 判断（推测/建议） |
|---|---|---|---|---|
| **TraceWeave** | `in:name` 搜索 **81** 个结果；抽查前 10 个中有多个精确小写同名仓库，例如 [gokeshenzhen/TraceWeave](https://github.com/gokeshenzhen/TraceWeave)（145 stars，RTL/SoC 仿真调试 MCP）、[23cse311-team11/traceweave](https://github.com/23cse311-team11/traceweave)（API/分布式追踪平台）。作者账号下 `lhr0820/traceweave` 返回 404，当前可注册。 | **已占用**：[traceweave](https://pypi.org/project/traceweave/) 0.1.2，摘要为 “Distributed tracing and observability for AI agents. Datadog for AI Agents.”；`traceweave-app`、`traceweave-desktop`、`traceweave-search`、`traceweave-dev` 均为 404。 | `traceweave.com` 有站点 “Traceweave — Security State Intelligence for SaaS, AI & Enterprise Identity”，RDAP 注册于 2025-05-22、到期 2027-05-22；`traceweave.org` / `.net` / `.eu` / `.info` 均有内容；`.io` DNS 有解析但 TLS 校验失败；`.dev` / `.app` 探测时无 DNS 解析。 | **语义最佳但命名空间最拥挤**。适合做品牌展示名；工程上应使用 `lhr0820/traceweave` 之类命名空间仓库，并以 `traceweave-app` / `traceweave-desktop` 作为 PyPI 包名。 |
| **SilkTrace** | `in:name` 搜索 **1** 个结果：[veeradineshd/SilkTrace](https://github.com/veeradineshd/SilkTrace)（1 star，纺织生产分析/缺陷检测）。 | **未占用**：`silktrace` 返回 404；`silktrace-app`、`-desktop`、`-search`、`-dev` 也均 404。 | `silktrace.com` RDAP 显示 2011 年注册、2027 年到期，但 HTTPS 未响应；`silktrace.app` 是 SEO 站点 “SEO research and site audits | SILKTRACE”；`.io` / `.dev` 探测时无 DNS 解析。 | **最干净的备选**。GitHub/PyPI 几乎无冲突，发音顺口；但 silk 更偏「丝滑/丝绸」，Web 意象弱于 TraceWeave。 |
| **WebWeaver** | `in:name` 搜索 **260** 个结果；抽查有 [langdalebecks204-bit/webweaver](https://github.com/langdalebecks204-bit/webweaver)（20 stars，网络设备巡检）、[Scribe-Labs/webweaver](https://github.com/Scribe-Labs/webweaver) 等精确同名。 | **已占用**：[WebWeaver](https://pypi.org/project/WebWeaver/) 1.2.3，摘要 “A package used for web crawling”。 | `webweaver.com` 有站点；与 Adobe Dreamweaver 语感接近。 | 通用词过强、抓取/建站语义过窄，且已高度占用，不推荐。 |
| **Arachne** | `in:name` 搜索 **688** 个结果；有 [PlatformLab/Arachne](https://github.com/PlatformLab/Arachne)、[uber/arachne](https://github.com/uber/arachne)、[AvroraCL/arachne](https://github.com/AvroraCL/arachne) 等知名精确同名。 | **已占用**：[Arachne](https://pypi.org/project/Arachne/) 0.5.0，摘要 “API for Scrapy spiders”。 | `arachne.com` 是美发工具站点；作为希腊神话蜘蛛女妖名，被大量项目/公司使用。 | 意象强但极不独特，且和爬虫/安全工具关联很强，不推荐。 |
| **Cobweb** | `in:name` 搜索 **695** 个结果；有 [shynome/cobweb](https://github.com/shynome/cobweb)、[cloudflare/cobweb](https://github.com/cloudflare/cobweb)、[stewartmckee/cobweb](https://github.com/stewartmckee/cobweb) 等精确同名，其中后者就是 web crawler。 | **已占用**：[cobweb](https://pypi.org/project/cobweb/) 1.0.0，摘要 “A scaffold for building and deploying powerful and robust webapps”。 | `cobweb.com` 有站点；英语常用词，商标/品牌显著性弱。 | 与「蛛网」直译对应，但歧义、占用和负面「陈旧蛛网」联想较多，不推荐。 |
| **TraceNet** | `in:name` 搜索 **93** 个结果；有 [stackgenhq/Tracenet](https://github.com/stackgenhq/Tracenet)、[alguien-gh/tracenet](https://github.com/alguien-gh/tracenet) 等精确同名。 | **已占用**：[tracenet](https://pypi.org/project/tracenet/) 0.1.5，摘要为 LLM/agent 追踪中间件。 | `tracenet.com` 探测时无 DNS 解析。 | 可读性好，但 “Net” 容易让人误以为是网络协议/监控/ neural network，且与 AI tracing 赛道冲突明显。 |
| **Silkweb** | `in:name` 搜索 **26** 个结果；有 [cmu-sei/SilkWeb](https://github.com/cmu-sei/SilkWeb)、[silkweb-protocol/silkweb](https://github.com/silkweb-protocol/silkweb) 等。 | **已占用**：[silkweb](https://pypi.org/project/silkweb/) 0.2.0，摘要 “LLM-native Python web scraping library.” | `silkweb.com` 有站点；已有同名 Spider Web Protocol 与抓取库。 | 与「丝网」对应但太短、太通用，且已有抓取/协议生态冲突，不推荐。 |
| **ArachTrace** | `in:name` 搜索 **0** 个结果；作者账号下 `lhr0820/arachtrace` 也为 404。 | **未占用**：`arachtrace` 返回 404；`arachtrace-app` 等变体也 404。 | `arachtrace.com` / `.io` / `.dev` 探测时无 DNS 解析；`.com` RDAP 查询返回 404（需注册商二次确认）。 | 独特性最高，但发音拗口、首字母缩写 AT 不够直观，适合做备用代号而非主品牌。 |

### 1.3 额外查证与商标冲突

**【查证到的事实】**

- 公开网页搜索未发现 TraceWeave、SilkTrace、WebWeaver、Arachne、Cobweb 的明确商标注册记录；但 Justia 商标数据库被 Cloudflare 拦截，USPTO 官方库未能直接完成结构化检索，因此这不是商标 clearance。
- 现实中已有的同名/近名软件实体：
  - TraceWeave：RTL/SoC 仿真调试 MCP、AI agent 可观测性包、SaaS/AI 身份安全站点、纺织操作系统、Phase-TITAN 相关站点等。
  - SilkTrace：纺织生产分析仓库、SEO 审计站点。
  - WebWeaver：抓取平台、AI 建站、负载均衡、网络巡检等。
  - Arachne / Cobweb：大量开源项目与公司/产品使用。
  - SilkWeb：Spider Web Protocol、LLM-native 抓取库。
- 作者账号 `lhr0820` 下 `traceweave`、`TraceWeave`、`silktrace`、`arachtrace`、`traceweave-app`、`traceweave-desktop`、`traceweave-hub` 均返回 404，说明这些仓库名在该账号下当前可用。

**【推测/建议】**

- 在商标注册层面，Arachne、Cobweb、WebWeaver 属于通用词/神话名/常见复合词，显著性弱；TraceWeave 和 SilkTrace 更具造词性，但 TraceWeave 已被多个软件实体采用，存在较明显的品牌混淆风险。
- 如未来有商业化、上架应用商店或海外发行计划，建议在确定英文名后，在目标市场（至少中国、美国、欧盟）做正式商标检索。

---

## 2. 最终推荐英文名

### 2.1 主推：TraceWeave（中文名：蛛丝马迹）

**【推测/建议】**

推荐把 **TraceWeave** 作为产品品牌展示名，中文副名固定为「蛛丝马迹」。

理由：

1. **发音**：/treɪs wiːv/，两个音节组，重音自然，中英文用户都容易读；比 ArachTrace 顺口，比 WebWeaver 更短。
2. **含义**：`trace` 对应「踪迹、线索、追溯」，`weave` 对应「编织、网状结构」，组合起来正好表达「沿线索编织互联网信息网」。
3. **与「蛛丝马迹」的对应**：中文强调「细微痕迹」，TraceWeave 强调「追踪并编织这些痕迹」；蜘蛛网、线索、交叉验证三层意思都能覆盖，且比 Cobweb/Arachne 更不局限在「蜘蛛」字面。
4. **扩展性**：不绑定磁力搜索；可自然扩展到网页、文件、站点关系、公开数据源、社交线索、DHT 采样等。
5. **仓库可用性**：`lhr0820/traceweave` 当前 404，可在作者命名空间下使用。
6. **域名/包名现实约束**：`traceweave.com/.org/.net/.eu/.info` 均已被使用，PyPI `traceweave` 也已占用；因此应把 TraceWeave 作为「品牌名」，把工程标识拆开处理：
   - GitHub 仓库：`lhr0820/traceweave`（或 `lhr0820/traceweave-desktop`）。
   - PyPI 发行包：`traceweave-app` / `traceweave-desktop`（当前均 404）。
   - Python import 名：可用 `traceweave`（包名与 import 名不必完全一致）。
   - 官网：优先争取 `traceweave.dev` / `traceweave.app`（DNS 探测未解析，需注册商确认），或直接用 GitHub Pages 子域名。

### 2.2 备选切换条件：SilkTrace

**【推测/建议】**

若你把「PyPI 主包名可精确占用」和「品牌一致性」放在发音/语义之上，建议改用 **SilkTrace**：

- GitHub 仅 1 个同名仓库，PyPI `silktrace` 完全空闲；
- 仍保留「丝/网/追踪」意象，中文仍可配「蛛丝马迹」；
- 缺点是 `silktrace.com` 已注册、`silktrace.app` 已被 SEO 站点使用，且 silk 的「丝滑」联想强于「蛛网」。

### 2.3 不推荐项排序

**【推测/建议】**

`WebWeaver ≈ Arachne ≈ Cobweb ≈ Silkweb ≈ TraceNet > ArachTrace > SilkTrace > TraceWeave`（从左到右：越左越不推荐）。主因分别是通用词化、生态冲突、语义过窄或发音不顺。

---

## 3. Tagline 建议

**【推测/建议】**

| 编号 | 中文 tagline | 英文 tagline | 风格 |
|---|---|---|---|
| 1 | 沿蛛丝马迹，织出互联网全貌。 | Weave the web. Trace every clue. | 品牌感强，适合 README 顶部 |
| 2 | 不只搜索，更会追踪、关联与挖掘。 | Beyond search: trace, connect, uncover. | 直接体现 multidimensional mining |
| 3 | 把散落网络的线索，连成答案。 | Connect the scattered threads of the web. | 偏解释型，适合官网首屏 |
| 4 | 你的互联网线索织网器。 | Your web of clues. | 简短，适合 Logo 下方 |
| 5 | 从一条线索，织出一张知识网。 | One clue. One woven web of knowledge. | 偏故事感，适合宣传图 |

优先推荐第 1 组作为主 tagline，第 2 组作为功能描述副标题。

---

## 4. README 顶部介绍文案草案（200 字以内）

**【推测/建议】**

> 蛛丝马迹（TraceWeave）是一款面向互联网信息挖掘的开源桌面工具。它像一张会思考的蜘蛛网，从网页、站点、索引与公开数据源中沿线索追踪、横向扩展、交叉验证，把分散的页面、文件、链接与磁力信息串成可检索的知识脉络。无论是查找资料、测绘网站、追踪来源，还是发现开放资源，蛛丝马迹都帮助你从「搜到」走向「看懂」和「连起来」。

---

## 5. 开源品牌建设清单

### 5.1 GitHub 仓库描述与基础设置

**【推测/建议】**

- 仓库名：`lhr0820/traceweave`（已查证 404，可注册）；若担心全局重名，使用 `lhr0820/traceweave-desktop`。
- 仓库描述（≤ 100 字符建议）：
  - `蛛丝马迹 TraceWeave：多维度互联网信息挖掘桌面工具`
  - 或英文：`TraceWeave — multidimensional web intelligence & OSINT desktop tool`
- 主页链接：优先 `traceweave.dev` / `traceweave.app`（注册前确认），否则用 GitHub Pages。
- 语言：Python；勾选 Issues、Discussions（可选）、Wiki（可选）。
- Logo/视觉：蜘蛛网 + 折线路径 + 放大镜/节点，避免直接画真实蜘蛛造成恐惧感。
- 徽章：build、license、Python 版本、PyPI 版本（若发布）、stars、PRs welcome。

### 5.2 Topics 标签建议（至少 10 个）

**【推测/建议】**

```text
osint
web-scraping
web-crawler
information-retrieval
search-engine
data-mining
knowledge-graph
desktop-app
python
python-desktop
link-discovery
web-intelligence
investigation
research-tools
data-exploration
magnet-links
dht
bep51
traceweave
蛛丝马迹
```

说明：前 15 个偏功能发现，后几个用于品牌与特定能力沉淀；GitHub topics 不宜堆砌过多，可先选 12–15 个，后续按真实功能增加。

### 5.3 README 结构建议

**【推测/建议】**

1. 顶部：Logo、中文名 + 英文名、tagline、徽章、一句话定位。
2. 简介：强调「多维度互联网信息挖掘」，再列举磁力、网页、站点、链接等具体场景。
3. 核心能力：
   - 多源搜索与聚合；
   - 线索追踪与路径回放；
   - 站点/链接关系可视化；
   - 本地历史与去重合并；
   - 代理与源健康检测；
   - DHT / BEP-51 等扩展能力。
4. 快速开始：安装、运行、首次配置、最小示例。
5. 截图 / GIF：主界面、搜索结果、关系图、设置页。
6. 使用场景：资料调研、站点测绘、资源发现、线索核验。
7. 路线图：明确「磁力只是其中一种数据源」。
8. 贡献：链接 `CONTRIBUTING.md`。
9. 许可证：Apache-2.0（若按下文推荐）。
10. 免责声明：遵守目标网站条款、隐私与当地法律；不用于非法入侵。

### 5.4 LICENSE 类型建议

**【查证到的事实】**

- MIT：宽松，允许商用、修改、闭源再分发；仅需保留版权和许可声明；不提供明确专利授权。
- Apache-2.0：宽松，允许商用、修改、闭源再分发；包含明确专利授权、商标条款和变更说明要求；合规文本比 MIT 长。
- GPL-3.0：强 copyleft；派生作品通常需继续以 GPL-3.0 开源；对闭源商业化不友好。

**【推测/建议】**

推荐 **Apache-2.0**：

- 符合「个人开发者 + 希望宽松使用 + 可能商业化」的前提；
- 比 MIT 多一层专利授权保护，适合未来接受企业贡献或商业合作；
- 不像 GPL-3.0 那样限制下游闭源使用；
- 若你追求极简和最大传播，可选 MIT；若你明确希望防止闭源商业化，才选 GPL-3.0。

操作建议：在根目录放置 `LICENSE`（Apache-2.0 全文），在 `README.md` 写 `Licensed under Apache-2.0`，在 `pyproject.toml` 写 `license = { text = "Apache-2.0" }` 或使用 SPDX 表达式。

### 5.5 CONTRIBUTING.md 要点

**【推测/建议】**

- 开发环境：Python 版本、虚拟环境、依赖安装命令、桌面运行方式。
- 代码规范：格式化/lint/type check 命令，命名与目录约定。
- 测试：单元/集成测试命令；新增数据源或爬虫至少提供离线 fixture。
- 提交规范：`feat(scope): ...`、`fix(scope): ...`、`docs: ...`，与当前仓库提交风格保持一致。
- 新数据源接入：源定义、健康检测、代理需求、分页规则、去重策略、限速与 robots/条款说明。
- 隐私与安全：不要提交真实 Cookie/Token/用户数据；敏感配置使用占位符。
- PR 流程：先开 Issue 讨论大改动；一个 PR 一个主题；附截图/日志/验证步骤。
- 行为准则：友好沟通，禁止人身攻击；可引用 Contributor Covenant。

### 5.6 Issue 模板要点

**【推测/建议】**

- Bug report：
  - 版本 / OS / Python 版本；
  - 复现步骤；
  - 期望行为 vs 实际行为；
  - 日志（脱敏后）与截图；
  - 涉及的数据源/搜索词/代理配置。
- Feature request：
  - 使用场景；
  - 目标数据源或能力；
  - 预期输出格式；
  - 是否愿意提交 PR。
- New source request：
  - 站点名称与 URL；
  - 是否需要代理/登录；
  - 分页与反爬限制；
  - 是否允许公开抓取；
  - 示例页面与字段映射。

### 5.7 PR 模板要点

**【推测/建议】**

- 关联 Issue：`Closes #123`。
- 变更类型：feature / fix / docs / refactor / chore / data-source。
- 变更摘要：3–5 条。
- 验证方式：命令、测试、手动步骤。
- 影响范围：是否改变数据库 schema、配置字段、数据源协议、UI。
- 兼容性：是否需要迁移旧数据。
- 检查清单：lint/test 通过、无敏感信息、文档已更新、截图已附（UI 变更）。

---

## 6. 落地风险与最终行动建议

**【推测/建议】**

1. 若决定用 TraceWeave：立即注册作者命名空间仓库 `lhr0820/traceweave`，并抢占 PyPI `traceweave-app` / `traceweave-desktop`；不要依赖已被占用的 `traceweave`。
2. 官网先用 GitHub Pages，同时向注册商确认 `traceweave.dev` / `traceweave.app` 是否可注册；不要购买无关的 `traceweave.com/.org/.net`。
3. 在 README 和包装中始终写「蛛丝马迹 TraceWeave」，避免与已有的 RTL/AI tracing/安全/纺织同名项目混淆。
4. 若未来收到商标异议或需要统一包名，切换到 SilkTrace 的成本可控：中文名不变，英文品牌可平滑过渡。
5. 正式开源前做一次商标检索与域名注册商确认；本报告的商标部分不构成法律意见。

---

## 7. 主要查证来源

- GitHub Search REST API：https://api.github.com/search/repositories?q=traceweave%20in%3Aname
- GitHub Search REST API：https://api.github.com/search/repositories?q=silktrace%20in%3Aname
- GitHub Search REST API：https://api.github.com/search/repositories?q=webweaver%20in%3Aname
- GitHub Search REST API：https://api.github.com/search/repositories?q=arachne%20in%3Aname
- GitHub Search REST API：https://api.github.com/search/repositories?q=cobweb%20in%3Aname
- GitHub Search REST API：https://api.github.com/search/repositories?q=tracenet%20in%3Aname
- GitHub Search REST API：https://api.github.com/search/repositories?q=silkweb%20in%3Aname
- GitHub Search REST API：https://api.github.com/search/repositories?q=arachtrace%20in%3Aname
- PyPI JSON API：https://pypi.org/pypi/traceweave/json
- PyPI JSON API：https://pypi.org/pypi/silktrace/json
- PyPI JSON API：https://pypi.org/pypi/webweaver/json
- PyPI JSON API：https://pypi.org/pypi/arachne/json
- PyPI JSON API：https://pypi.org/pypi/cobweb/json
- PyPI JSON API：https://pypi.org/pypi/tracenet/json
- PyPI JSON API：https://pypi.org/pypi/silkweb/json
- PyPI JSON API：https://pypi.org/pypi/arachtrace/json
- Verisign RDAP: https://rdap.verisign.com/com/v1/domain/traceweave.com
- Verisign RDAP: https://rdap.verisign.com/com/v1/domain/silktrace.com
- TraceWeave RTL MCP: https://www.mcpworld.com/en/detail/74882eee3166eb81b430bd17ac4571eb
- USPTO 商标搜索入口：https://www.uspto.gov/trademarks/search
- Justia 商标搜索入口：https://trademarks.justia.com/
