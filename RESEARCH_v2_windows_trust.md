# v2.0 架构调研：Windows 分发信任链（代码签名 / SmartScreen 信誉 / Inno Setup 打包）

> 说明：本次调研分两部分。仓库现状部分基于直接阅读 `HANDOFF.md`（§4/§6/§18/§19/§20）、`README.md`（构建与打包、无头浏览器两节）、`MagnetSearch.spec`/`MagnetSearch-cli.spec`、`build_headless_addon.py`、`TECH_DESIGN.md`、`PROPOSAL_v2.md` 得出，均为代码/文档事实，非推测。外部方案部分，本环境没有通用网页搜索引擎工具，只能对已知的权威 URL 做直接抓取：Microsoft Learn 的 Artifact Signing 概览/FAQ 页、SignPath Foundation 开源项目页、Microsoft WDSI 误报提交页三者抓到了可读正文，下文标注「已核实」的条目均来自这三页的实际内容；Azure 官方定价页（客户端 JS 动态渲染）与 Inno Setup 官方帮助页（frame 结构）本次抓取只拿到页面外壳、未能取得具体价格数字和条款原文，下文涉及这两处的具体数字一律标注「未现场核实，以官方页面当期数据为准」，不编造数字，改用业界公开认知的区间描述。

---

## 0. 仓库现状盘点（先锚定事实）

- **构建产物现状**：两个 PyInstaller spec——`MagnetSearch.spec`（UI，oneDir，瘦身前 ~224MB，v2.0 第一步已把 `collect_all('playwright')` 改成 `excludes=['playwright']`，预计瘦身到 ~120MB 但尚未实测验证真实体积）、`MagnetSearch-cli.spec`（CLI，~34MB，一直不含 playwright）。另有 `build_headless_addon.py` 生成可选的 `MagnetSearch-headless-addon.zip`（纯 Python 包目录，不是可执行文件，`pip install --target` 产出，手动解压放到主程序同级目录）。打便携包用 `Compress-Archive` 打 zip，不经过安装程序。
- **没有 Inno Setup 脚本**：对仓库根目录及全仓库搜索 `*.iss` 零匹配。尽管 `TECH_DESIGN.md` 的路线图把「打包（PyInstaller + Inno Setup）、安装包与文档定稿」列为 **M3**（未来项），`PROPOSAL_v2.md` 也把「Windows 分发信任链（代码签名/Defender/Inno Setup）」列为 §4「⛔ 未调研，待定，占位」——当前仓库的真实分发形态是「免安装 exe（oneDir）+ 便携 zip + 可选组件 zip」三件套，**不是**一个真正的安装程序。本报告正是为了填上 `PROPOSAL_v2.md` §4 这个占位。
- **代码签名现状**：`README.md`「打包为 exe」一节原文：「onedir 版不可单独移动 exe，需整个文件夹一起分发；**Windows Defender 对未签名 PyInstaller 程序偶有误报，属正常现象，代码签名证书为 M3 待办**」。`HANDOFF.md` §18（2026-12-10）与 §19（2026-12-21，订正版、以此为准）两次把「代码签名（Defender 误报）、Inno Setup 安装包（M3 遗留）」列为仍然待办，且在订正版待办清单里排在**第 4 位**（排在「源状态栏拥挤」「打包体积瘦身」「日志落盘」之后）。

结合以上三点：这是一个**个人单机工具**、**当前连安装程序本身都还没做**、**项目自己的待办排序里信任链问题优先级本来就靠后**的场景——这组事实直接决定了下文第 4 节的建议基调。

---

## 1. 个人/小团队开发者的低成本代码签名方案对比

| 方案 | 申请门槛 | 价格区间 | 续费/维护成本 | 与 PyInstaller + Inno Setup 的集成方式 |
|---|---|---|---|---|
| **Azure Trusted Signing**（官方已更名 **Artifact Signing**，见下方说明） | 必须是 **按量付费(PAYG)或企业协议 Azure 订阅**——免费/试用/赞助版订阅**不可用**（已核实，FAQ 原文明确回答 No）；个人身份走 Microsoft Entra Verified ID + Authenticator + Face Check + 政府签发证件的「个人身份验证」流程，机构身份走组织级验证，本质是把传统 CA 的 KYC 搬进了 Azure 自家流程 | 按月订阅 + 按签名量计费，公开资料显示显著低于传统 EV 证书年费（具体数字官方定价页为 JS 动态渲染，**未现场核实**，以 `azure.microsoft.com` 当前 Artifact Signing 定价页为准）；已核实计费**不按比例分摊**，开通当月按整月计 | 证书有效期短（数天级）且由 Azure 后台**自动轮换**，开发者不需要像传统证书那样自己保管/更新 `.pfx` 或硬件 Token；已核实**删除证书配置文件不会吊销已发出的历史签名**，老版本签名继续有效 | 用 `AzureSignTool`（或 Azure 提供的 `signtool` 集成）在 PyInstaller 产物构建后签名；Inno Setup 生成的 `setup.exe` 本身也是独立 PE 文件，**需要单独再签一次**，容易被漏签；CI 场景可用 GitHub Actions 的 Trusted/Artifact Signing 官方 action 配合 service principal |
| **SignPath Foundation**（面向开源项目免费签名） | 需要通过 `signpath.io` 的「Join the community / Request a Demo」**申请审核**，不是自助即开即用（已核实官方开源项目页原文：「SignPath provides open-source projects with powerful yet user-friendly security and code-signing tools - available at no cost」，但同时要求项目走 CI/CD 连接器——本仓库目前只有本地 git、没有推送到 GitHub、没有 CI，这是申请前要先补的前置条件） | 对符合条件的开源项目**免费**（赞助制） | 证书/私钥由 SignPath 托管，开发者不需要自己管理密钥；续期由 SignPath 负责 | 典型用法是 CI（GitHub Actions/Jenkins/Azure DevOps 等）里构建产物上传到 SignPath 做远程签名再取回；本项目当前是纯本地手工 `$PY -m PyInstaller` 构建，要接入需要先补齐「公开仓库 + 最小 CI 工作流」这一段工程量，不是改一行配置就能用 |
| **传统 OV/EV 代码签名证书**（DigiCert/Sectigo/GlobalSign/SSL.com 等） | OV 证书个人也可申请，但近年主流 CA 越来越倾向要求对公/组织实体；EV 证书门槛更高（通常要求注册企业主体），多数 CA 已不向纯个人开发者出售 EV | 公开市场认知：OV 大致年费百余到数百美元量级，EV 大致数百到上千美元量级（**未现场核实具体价目，购买前应以目标 CA 官网当期报价为准**），且常附带需要购买 USB 硬件 Token 或云 HSM 托管的额外费用 | 年费制，到期需重新核验身份（EV 尤甚），是持续性成本；证书到期还要重新接入构建流程 | 拿到证书后用 `signtool sign /a /fd sha256 /tr ... /td sha256` 分别对 PyInstaller 产物 exe 和 Inno Setup 的 `setup.exe` 签名，资料最成熟、CI 文档最全 |

> **命名说明（已核实）**：Microsoft Learn 上该服务的概览页标题现为「What is **Artifact Signing**?」、FAQ 页标题为「**Artifact Signing** FAQ」、定价页标题为「**Artifact Signing** - Pricing」——官方已把 **Azure Trusted Signing / Trusted Signing** 这个名字换成了 **Artifact Signing**（或 Azure Artifact Signing）。网上大量教程/博客仍在用旧名，搜索和核对资料时需注意这个改名，避免误以为是两个不同的服务。

---

## 2. 签了名仍可能被 SmartScreen 误报：业界的申诉与建信誉做法

**先说结论**：代码签名是「必要不充分条件」——它能把 SmartScreen 从「红色强阻断（未知发布者）」降级为「黄色警示（信誉建立中）」，但**不能保证新发布/低下载量的程序立刻零提示**。真正消除提示依赖的是「时间 + 下载量」积累起来的发布者声誉，签名只是让这个声誉积累过程能够开始，申诉是加速手段、不是保证手段。

业界实际做法：

1. **提交 Microsoft Security Intelligence (WDSI) 误报申诉**（已核实入口仍然开放：`microsoft.com/en-us/wdsi/filesubmission`，抓到的表单字段包含检测类别选择「PUA/误报(FP)」、检测名称 `detectionName`、签名版本 `signatureVersion`、补充说明等）。流程是：先在被误报的机器上截取 Defender 报出的具体 detection name，按「软件开发者 → 报告误报」路径提交，等待微软人工/自动复核，通常数天到数周不等，单次提交不保证一次性解决，新版本发布后往往需要重新提交。
2. **用同一个签名身份持续发布多个版本**：SmartScreen 的信誉模型是挂在「发布者身份」（证书/Trusted-Artifact Signing 账号）上累积的，频繁更换签名方式（比如这次用证书 A、下次换证书 B，或者时签时不签）等于每次都把声誉计数器清零重新开始，是最容易被忽视的反模式。
3. **稳定、被广泛信任的分发渠道**：用 GitHub Releases 这类被广泛信任的托管源发布下载链接，比挂在个人网盘/广告重定向类下载站更不容易触发「来源不常见」这类附加风险评分——这是和签名正交的另一个信誉信号。
4. **不建议的路径：上架 Microsoft Store 规避 SmartScreen**。Store 应用确实走另一套信任模型、天然绕开独立 exe 的声誉判定，但对磁力/字幕/成人内容站点聚合这类功能方向，Store 的内容审核政策风险大概率高于 Defender 误报本身带来的麻烦，不建议作为解决路径。
5. **验证签名是否真正生效**：FAQ 里特别提到一个容易踩的坑——SignTool 命令行返回「Command succeeded」不代表文件签名检查器里一定看得到签名（常见原因是清单文件处理时机或增量构建缓存问题），构建流程里应该加一步独立的签名校验（如 `signtool verify /pa`），不能只看构建命令退出码——这和 `HANDOFF.md` §6 第 10 条「PyInstaller 链式构建静默跳过、必须核对产物时间戳」是同一类「构建成功 ≠ 产物正确」的教训，值得放在一起提醒。

---

## 3. Inno Setup 打包单机工具的最佳实践与本项目取舍

| 要点 | 通行做法 | 结合本项目的建议 |
|---|---|---|
| 安装路径 | 每用户安装用 `{localappdata}\Programs\<App>`（`PrivilegesRequired=lowest`）；需要全机安装则用 `{pf}\<App>`（`PrivilegesRequired=admin`）；`PrivilegesRequiredOverridesAllowed=dialog` 可以让用户在安装时二选一 | 建议默认 `lowest` + 装到 `{localappdata}\Programs\MagnetSearch`。理由：项目数据目录本来就已经是 `%LOCALAPPDATA%\magent`（README/HANDOFF 已确认），每用户安装与现有数据目录策略天然一致；个人单机工具没有「多用户共享安装」的真实需求 |
| 是否需要管理员权限 | 只有要写系统目录/注册表 `HKLM`/安装系统服务时才需要 `admin` | **不需要**。本项目没有这类需求，强行要管理员权限只会多一次 UAC 弹窗摩擦，也更容易被安全软件启发式多看一眼 |
| 卸载清理 | Inno Setup 默认只删它自己装的文件/注册表项，不动用户数据目录 | 这个默认行为是对的，建议**不要**改成自动删除 `%LOCALAPPDATA%\magent\`（数据库/配置/日志）；可以在卸载时用 `[Code]` 的 `CurUninstallStepChanged` 弹一个「是否同时删除本地数据和配置」的可选对话框，默认选「否」。Playwright 的 `%LOCALAPPDATA%\ms-playwright` 浏览器内核与安装包无关，同样不应被卸载流程触碰 |
| 开机自启 | 常驻后台类工具才适合装完默认勾选自启 | **不建议默认开启**。这是「用户主动打开才搜索」的工具，不是常驻服务；默认自启本身也是部分安全启发式判定里的负面信号之一。如果确实想要「开机自动跑爬虫攒索引」，应做成应用内设置里**默认关闭的可选开关**，而不是安装程序层面的默认行为 |
| 构建期联动坑 | — | 呼应 `HANDOFF.md` §4「先 `taskkill` 否则 `libtorrent.pyd` 被锁」的教训：安装/卸载时如果 `MagnetSearch.exe` 还在跑，同样会锁文件导致覆盖安装或卸载失败，建议 Inno Setup `[Code]` 里加一步检测进程并提示先关闭 |
| 容易漏签的部分 | — | 如果走代码签名，**`setup.exe` 本身也是一个独立 PE 文件，需要单独签**；很多教程只提醒签「主程序」，漏签安装程序本身是常见疏忽 |
| 可选组件 | Inno Setup 的 `Components` 机制可以让用户勾选要不要安装某个可选功能包 | 当前 `headless_addon.zip`（playwright 组件）是独立分发、手动解压放置，不走 Inno Setup。如果 v2.0 决定做安装程序，可以顺手把它做成一个可勾选的 Components 项，但这超出本次「信任链」调研范围，仅作连带提示 |

---

## 4. 结合项目现状的明确建议

### 4.1 这次 v2.0 要不要签名、要不要做 Inno Setup 安装包

**明确建议：这次 v2.0 都不做**，继续把「代码签名」和「Inno Setup 安装包」排在 v2.0 范围之外（或者放在收尾阶段的「锦上添花」项，不是必须项）。

理由：

1. **项目性质**：个人、非商业分发的小众单机工具（磁力/字幕/成人内容站点聚合），分发范围大概率是作者自己和小圈子，不是面向不特定公众的大规模分发。`README.md` 已经把 Defender 误报明确写成「正常现象」并让用户知情，这不是一个正在造成实际阻塞的问题。
2. **两条低成本路径都有非代码的前置工作量和不确定性**：Azure Artifact Signing 需要开一个真实付费 Azure 订阅并完成个人身份核验（政府证件 + Face Check），不是「装个库」就能用；SignPath Foundation 免费但需要先把项目推到公开 GitHub 仓库并搭一套最小 CI，而且本项目的内容方向（磁力/成人站点聚合）能否通过 SignPath 的开源项目审核**没有确定答案**，需要实际申请才知道，不能假设一定通过。传统 EV/OV 证书对纯个人开发者反而是三者里门槛和长期成本最不友好的一个。
3. **签了名也不能让误报问题「消失」**：第 2 节已经说明，SmartScreen 的声誉冷启动期依然存在，短期内看不到立竿见影的效果，投入产出比进一步打折扣。
4. **项目自己的待办排序已经给出了答案**：`HANDOFF.md` §18、§19 两次交接都把「代码签名 + Inno Setup 安装包」排在待办清单**最后一位**（排在源状态栏拥挤、打包体积瘦身、日志落盘之后），这是对项目最熟悉的维护者自己的本能判断，本次调研的结论与这个直觉一致，是佐证而非颠覆。

### 4.2 优先级排序建议

按价值从高到低，信任链工作应排在以下几项**之后**：

1. `PROPOSAL_v2.md` §6：文档与代码不一致修复（UI/爬虫进程隔离描述）——成本极低，随手做。
2. `PROPOSAL_v2.md` §3：死代码治理（`rotating.py` 里未注册的 `LaowangSource`/`SkrbtSource`）——成本低，已有明确处理方案。
3. 日志落盘可观测性（`%LOCALAPPDATA%\magent\logs\app.log` + `RotatingFileHandler`）——直接帮作者和未来的维护者定位问题，成本低、收益实打实，且 §19 待办清单里排在信任链之前。
4. `HANDOFF.md` §20 打包瘦身的验证收尾——已经动手（排除 playwright）但**尚未实测构建出真实体积数字**，属于「已经开始的半成品」，应优先补完，而不是放着不管又去开一个新工作项。
5. 再往后，才轮到代码签名/Inno Setup 安装包。

### 4.3 触发重新评估的条件（不是一刀切「永远不做」）

1. 项目决定公开发布到 GitHub 并面向不特定陌生人分发（而不是现在的「自用 + 小范围」），信任链问题的影响面会质变；
2. 实测 Defender 误报频率明显上升、或开始影响作者自己日常更新体验（比如每次发新版都要手动点「仍要运行」，烦到值得专门花时间解决）；
3. 决定要做 Inno Setup 安装包本身（这是独立于签名的决策，一旦做了安装包，顺带签一下安装包本身的边际成本很低，两件事可以合并执行，不必分两次做）；
4. 如果走 SignPath Foundation 路线，前置要求的「公开仓库 + CI」恰好因为其他原因（比如想给 172 个测试接自动化 CI）已经具备，届时申请的边际成本会大幅降低，可以顺手申请。

### 4.4 如果将来决定要做，方案优先级建议

**SignPath Foundation**（申请通过的话长期免费、零证书维护）**> Azure Artifact Signing**（SignPath 未通过或不想等审核、愿意为「立即可用 + 自动续期」付费）**> 传统 EV/OV 证书**（个人开发者门槛和长期成本最高的最后选项）。

---

## 结论

仓库现状显示，**打包环节至今连一个真正的安装程序都还没有**（没有 `.iss` 脚本，只有免安装 exe/zip + 可选组件包），代码签名也一直停留在 README 里「M3 待办」的状态，而项目自己两次交接记录都把这项工作排在待办清单最后——这组事实本身就是最强的信号。

外部方案调研确认：Azure Trusted Signing 已更名为 **Artifact Signing**，个人要用必须开真实付费订阅并完成身份核验；SignPath Foundation 对开源项目免费但需要先公开仓库、搭 CI、再走审核，且能否通过尚不确定；传统 EV/OV 证书对个人开发者门槛和年费最不友好。即使签了名，Microsoft WDSI 误报申诉虽然确实是官方开放的免费渠道，但 SmartScreen 的声誉积累仍需要时间和下载量，签名不是「一签就零误报」的保证。

**明确建议：这次 v2.0 不签名，也不急着做 Inno Setup 安装包**，把精力优先投向文档/代码一致性修复、死代码治理、日志落盘可观测性、以及已经开始但未验证收尾的打包瘦身——这四项无论成本还是确定性都明显更好；代码签名与安装程序留到项目决定公开分发给陌生人、或误报问题实际开始造成困扰时再重新评估，届时优先尝试 SignPath Foundation，其次 Azure Artifact Signing，传统证书作为最后选项。
