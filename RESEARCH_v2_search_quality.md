# 搜索质量诊断：为什么「搜索能力不佳、结果少、来源少、准确率不高」

> 调研方式：直接阅读 `magent/sources/*.py`、`magent/ui/main_window.py`、`magent/storage.py`、`magent/config.py`，并与 `README.md`、`HANDOFF.md`、`RESEARCH_v2_limitations_and_upgrade.md` 的既有记录交叉核对。所有结论均标注具体文件/函数依据，不做无代码支撑的猜测。
>
> **关于 K-5 的说明**：用户提到 `RESEARCH_v2_limitations_and_upgrade.md` 的 K-5 涉及"查询语法局限"——经核实，该文档的 K-5 实际内容是「`_call_bounded`/`race_mirrors` 线程生命周期可观测性治理」（对应 P3），与查询语法无关；对全文检索 `FTS`/`trigram`/`分词`/`全文索引`/`查询语法` 均无命中。也就是说该文档从未讨论过本地全文索引的查询语法局限，下文 1.3 节是全新诊断，不存在重复既有结论的风险。

---

## 1. 诊断发现

### 1.1 来源覆盖面：注册 12 个源，但「不挂代理」时真正有结果的通用源只有 3 个

**代码依据**：`magent/sources/__init__.py` 的 `SOURCES` 列表注册了 12 个源：

```python
SOURCES = [
    ApibaySource(), WujiSource(), HeimaSource(), NyaaSource(), DmhySource(),
    BitsearchSource(), SolidTorrentsSource(), KnabenSource(), YtsSource(),
    BtsowSource(), BtmoviSource(), HeimaciliSource(),
]
```

逐一核对后分三层：

1. **默认关闭（`enabled_by_default = False`），不参与常规「全部源」聚合**：
   - `BtsowSource`（btsow.py L45）：注释写明「2026-10 实测：门户域可达但搜索页恒空（站已死）」。
   - `BtmoviSource`、`HeimaciliSource`（protected_sites.py）：模块级文档字符串写明「2026-12 复测：两站均被反爬挡住（heimacili.org → Cloudflare「Just a moment」，btmovi.cyou → 403），普通 HTTP 与无头渲染都拿不到结果」。
   - 即：注册表里 12 个源，常规搜索时实际参与的最多只有 **9 个**。

2. **剩余 9 个「默认启用」的源里，3 个是垂直类型源，不是通用资源搜索**：
   - `NyaaSource`（nyaa.py）：文档字符串「日系/动漫资源为主」。
   - `DmhySource`（dmhy.py）：文档字符串「動漫花園……中文动漫 BT 站」。
   - `YtsSource`（yts.py）：文档字符串「YTS 数据源（电影向）」，API 是 `list_movies.json`，只返回电影。
   - 这 3 个源对非动漫、非电影的关键词（小说、音乐、软件、纪录片、游戏等）天然贡献为 0，并不是 bug，但意味着「全部源聚合 9 个源」这个数字对大多数非影视动漫类查询是虚高的，**真正通用的源只剩 6 个**：Apibay、Wuji(0cili)、Heima(heimabo)、Bitsearch、SolidTorrents、Knaben。

3. **这 6 个通用源里，又有一半需要代理才能连通**——这是本次调研中最具体、最直接能解释「来源少、结果少」的一条证据，来自 `README.md` 自己的实测记录（L107）：

   > 直连实测（2026-12）：apibay / 0cili / heimabo 不挂代理即可用；nyaa / dmhy / bitsearch / solid / knaben / yts 在本机需代理。

   对照 `knaben.py` 的模块注释「该域直连被墙，需配合代理使用」可以交叉验证这不是笔误。而 `config.py` 的 `DEFAULTS` 里 `"proxy": ""`（空字符串=直连），也就是说**如果用户没有在设置里配置代理，`nyaa`/`dmhy`/`bitsearch`/`solid`/`knaben`/`yts` 这 6 个「默认启用」的源，每一次搜索都会 0 贡献**——而其中 `bitsearch`、`solid`、`knaben` 恰恰是 6 个通用源里的 3 个，直接把「不挂代理」场景下真正有效的通用源压缩到 **Apibay + 0cili + heimabo 这 3 个**。这与用户反馈的「来源少、结果少、准确率不高」高度吻合：准确率下降是因为中文查询主要依赖 Apibay 的中英并行查询与相关性过滤（见 1.2），而非真正意义上的多源交叉验证。

   这一条本身不是代码缺陷（源适配器该写的「可达性探测」「失败熔断」「代理降级」都写了），而是一个**配置现状与用户感知之间的落差**：产品没有在用户第一次使用、或者每次搜索结果明显偏少时，主动提示「你有 6 个源因为没配代理而长期 0 贡献」；用户只能去底部的「源状态」面板才能看到黄色点（见 1.4 继续展开）。

### 1.2 单源召回率：两段式慢源的「每轮条数上限」会实质性限制结果数量

**代码依据**：

- `heimabo.py`：列表页每页 20 条，但 `_MAX_DETAILS = 10`（L42）只抓前 10 条的详情页（磁力哈希只在详情页里，见 L217-225 `_fetch_details`）。更关键的是详情页抓取**严格串行**：
  > 实测该站对同一会话的详情请求零并发容忍（3 并发就 302 弹回一半），顺序抓取则 10/10 全成（约 1.2s/个）

  即使把 `_MAX_DETAILS` 调大，串行抓取的时间成本也会线性增加，不是可以随便放大的参数——这是站点强加的限制，不是代码偷懒。单轮搜索上限天然是 10 条，要拿到该关键词的全部结果（该站每关键词最多 10 页×10条=100条，`more_rounds = 9`，heimabo.py L100）必须用户手动点 9 次「继续搜索」。

- `zero_cili.py`（Wuji/0cili，唯一国内可直连引擎）：`_MAX_DETAILS = 30`（L25），12 线程并发抓详情，单轮召回上限高于 heimabo，但该站**不支持 `&p=` 翻页**（模块注释 L27-28：「实测：0cili 忽略 &p= 翻页参数（各页内容相同）」），`more_rounds = 1`（L74）——「继续搜索」对它而言不是翻页，而是换成英文译名重新搜一次（`search_more` L81-87）。也就是说 0cili 的召回天花板基本就是「中文原词 30 条 + 英文译名 30 条」，无法像 Bitsearch 那样深翻。

- `bitsearch.py`：`more_rounds = 10`（L98），且真正支持 `&page=N` 翻页（`_fetch(query, page, timeout)`），所以 README 把它称为「继续搜索的主力」——但它恰恰是 1.1 节里「需要代理才能连通」的 6 个源之一，不挂代理时这个唯一支持深翻页的通用源直接是 0 贡献。

- 解析规则的脆弱性（结构性风险，非已发生故障）：`heimabo.py` 的 `_ROW_TITLE`/`_HASH` 正则精确绑定站点当前的 class 名（`result-resource-title`）和中文标签（`种子哈希：`），`zero_cili.py` 的 `_ROW` 正则精确绑定 `<tr>...<td class="result-title">...<td class="result-meta">...` 的嵌套顺序——这类强绑定 HTML 结构、没有降级容错的正则，一旦站点改版就会从「漏抓一部分」直接退化成「整页 0 条」，且不会抛异常（`re.search`/`re.finditer` 找不到就是空），表现上与「代理不通」完全一样，用户无法区分。

### 1.3 本地 FTS 全文索引召回率：2 字以内中文关键词会跳过 FTS，且失去相关性排序

**代码依据**：`magent/storage.py` 的 `search()`（L241-301）与 `_detect_fts_mode()`（L81-91）。

`_detect_fts_mode()` 优先尝试 `trigram` 分词器，失败才退回 `unicode61`（多数现代 SQLite 都支持 trigram，所以实际运行环境大概率是 trigram 模式）。在 trigram 模式下：

```python
if self.fts_mode == "trigram":
    fts_tokens = [t for t in tokens if len(t) >= 3]
...
short_tokens = [t for t in tokens if len(t) < 3] if self.fts_mode == "trigram" else []
```

代码自己的注释写得很直接：「trigram 索引匹配不了 <3 字的词元（实测 2 字查询恒 0 命中）」。所以 2 字以内的词元会被**整体排除出 FTS 查询**，改走 `t.name LIKE '%词%'` 的子串匹配（L272-274）。这带来两个实际影响：

1. **排序能力丢失**：`order_sql` 字典里 `"rank": "rank" if use_fts else "t.discovered_at DESC"`（L290）。如果查询全部由短词元组成（`use_fts = False`），用户即使在排序下拉框选了「相关度排序」，实际也会**静默退化成按发现时间排序**，没有任何提示——这是一个会直接影响「准确率」主观感受的点：排在前面的不是最相关的，是最近入库的。
2. **AND 语义偏严格**：`_fts_expr()`（L393-395）把多个词元各自加引号+前缀通配后用空格拼接，FTS5 `MATCH` 对空格分隔的多个 bareword 默认是 **AND**；短词元走 LIKE 时也是逐个 `AND` 拼接（L272-274 的 `for t in short_tokens` 循环）。也就是说无论是 FTS 还是 LIKE 分支，多关键词查询都要求**全部词元同时出现在标题里**才算命中，没有「任一命中即可，按匹配词数排序」这种更宽松的召回策略——对输入了多个限定词（比如片名+年份+分辨率）的用户，命中会比预期更少。

这两点是本地 DHT 索引这一路召回率偏低、以及用户感觉「排序结果不准」的直接代码依据，此前没有被任何现有文档记录过。

### 1.4 并发聚合搜索的「失败提示」只覆盖少数情形，网络不可达的源长期静默 0 贡献

**代码依据**：`magent/ui/main_window.py` 的 `_web_search()`（L631-648）、`_on_search_done()`（L650-665）、`_update_status()`（L857-867），并结合各源适配器自身的异常处理。

关键在于「谁会被算进 `self._failed`」：

```python
def _web_search(self, token, src, query):
    ...
    try:
        results = _call_bounded(lambda: src.search(query, timeout=timeout), self._budget_for(src, timeout))
        ...
        self.search_done.emit(token, src.id, results[:100], "")   # err 恒为空串
    except Exception as e:
        self._src_cooldown[src.id] = time.monotonic() + SRC_COOLDOWN_SEC
        self.search_done.emit(token, src.id, [], f"{type(e).__name__}: {e}")  # err 非空

def _on_search_done(self, token, src_id, results, err):
    ...
    if err:
        self._failed.append(src_id)   # 只有这里会进「失败列表」
```

而几乎所有源适配器自己的网络请求都用 `try/except` 把连接失败「吞」成了空列表，再正常返回，不向上抛异常：

- `apibay.py` `_fetch()`：`except (ValueError, OSError): return []`
- `knaben.py` `search()`：`except (ValueError, OSError): return []`
- `zero_cili.py` `_collect_rows()`：`except Exception: return []`
- `heimabo.py` `search()`：`except (ValueError, OSError): return []`

代理没配置/域名被墙时，`urllib` 的底层调用通常是**连接被拒绝或立即超时**，这类错误正好落在上述 `except` 分支里，被源自己捕获后返回 `[]`——根本不会传到 `_call_bounded` 外层的 `except Exception`。于是对调用方 `_web_search()` 而言，这是一次「成功调用、返回 0 条结果」，`err=""`，**不会**被加进 `self._failed`。

`_update_status()`（L864-865）里唯一会显示在状态栏的失败提示——`"（失败: " + ", ".join(...) + "）"`——因此只能捕捉到两类情形：（a）源内部代码本身抛出了未被捕获的异常；（b）`_call_bounded` 等到硬超时（`_budget_for` 算出的 22s/35s/45s）仍未返回、抛出 `TimeoutError`（这对应已有文档记录过的「btsow 黑洞」场景）。**结合 1.1 节的结论**：6 个需要代理的源在没配代理时的典型表现是「连接被拒绝→快速返回 `[]`」，不是「挂起到超时」，所以它们大概率根本不会出现在状态栏的失败列表里——用户看到的只是「共 N 条」里的 N 变小了，没有任何信号告诉他们「这 6 个源其实一条没搜」。要发现真相，用户必须主动去点开底部「源状态」面板看色点（README L151：绿/黄/红三态），这是一个分离的、非默认可见的 UI 路径。

这正是用户反馈「结果少、来源少」却「毫无感知」原因的最具体代码级解释。

### 1.5 搜索预算与超时：不是整体偏保守，真正瓶颈是源可达性而非超时数值

**代码依据**：`_budget_for()`（main_window.py L621-629）、`config.py` 的 `web_timeout` 默认值（12 秒）、`SRC_HARD_GRACE = 10.0`（main_window.py L48）。

```python
def _budget_for(self, src, timeout=None):
    t = float(self.cfg.get("web_timeout", 12)) if timeout is None else float(timeout)
    own = float(getattr(src, "search_budget", 0.0) or 0.0)
    return own if own > 0 else t + SRC_HARD_GRACE
```

逐源核对 `search_budget` 声明：只有 `heimabo.py`（45.0）和 `zero_cili.py`（35.0）显式覆盖了默认值，且两处注释都给出了实测依据（heimabo「实测单独搜一轮17s；并发时会被拖得更久」；0cili「两段式：列表 + 最多 30 个详情页；镜像被墙时会逐个超时」）——换句话说，**已知偏慢的两个两段式源，预算已经是基于实测数据专门调大过的**，不存在「作者设得太紧」的情况。其余 7 个源（apibay/nyaa/dmhy/bitsearch/solid/knaben/yts）都用默认的 `web_timeout(12) + 10 = 22` 秒硬超时，而这些源要么是单次 HTTP/RSS 调用（nyaa/dmhy 走 RSS，一次拿完不再翻)，要么是简单 JSON API（apibay/knaben/solid/yts），22 秒对一次简单请求是相当宽裕的——**真正限制它们结果数量的是 1.1/1.4 节的「代理不通，连接直接失败」，根本等不到超时就已经返回空**，调大超时数值对这类场景没有任何帮助。

因此，「预算整体偏保守」这个假设**调研后没有找到代码证据支持**，不宜作为诊断结论列出；真正值得关注的预算类问题是两个已知局限：

- `_MAX_DETAILS` 对结果条数的硬上限（已在 1.2 节展开，这是「每轮条数」上限，不是「超时时间」上限）；
- `SRC_COOLDOWN_SEC = 300` 秒的熔断冷却：一个源一旦被判定超时 0 结果或抛异常，5 分钟内不会再被尝试（`_web_search` L633 `if time.monotonic() < self._src_cooldown.get(src.id, 0.0): ... return`）。对「只是临时网络抖动」的源，这会让用户在熔断窗口内的后续搜索里**彻底看不到该源的任何尝试**，但这是合理的性能权衡（避免死站拖慢每次搜索），不构成召回率缺陷，仅在报告中如实记录其存在。

---

## 2. 改进建议

| # | 建议 | 对应病灶 | 复杂度 |
|---|---|---|---|
| S-1 | **搜索结果区显式区分「0 贡献」的原因**：把 `_on_search_done`/`_on_more_done` 里「成功但 0 结果」再细分为「真实 0 结果」vs「网络不可达（连接异常/DNS 失败，即便源自己内部 try/except 吞掉了，也可以在源基类的 `_http_get` 层面记录一个「本次调用是否命中网络层异常」的标志位，往上透传而不是直接吞成 `[]`）」，状态栏在有源判定为「不可达」时，追加类似「（N 个源因网络不可达未搜索，详见源状态）」的提示。 | 1.1、1.4 | 中 |
| S-2 | **在设置/首次搜索时主动提示未配代理的影响**：结合 `README.md` 已经记录的「apibay/0cili/heimabo 可直连，其余 6 个需代理」的实测结论，在 `cfg.get("proxy")` 为空且这 6 个源处于启用状态时，首次执行「全部源」搜索后在状态栏或一次性提示里告知用户「当前未配置代理，N 个源可能无法连通，建议查看源状态或配置代理」。不需要新的探测逻辑，只是把已知的静态事实（哪些源需要代理）在恰当时机展示出来。 | 1.1、1.4 | 小 |
| S-3 | **本地 FTS 短词元查询补一个「宽松排序」兜底**：当 `use_fts` 为 `False`（查询全部由 <3 字词元组成）时，`order_sql` 里 `"rank"` 选项直接退化为 `t.discovered_at DESC`——建议在用户选择「相关度排序」但本次查询无法用 FTS 排序时，状态栏给出提示（类似「当前关键词过短，已按时间排序」），而不是静默切换，避免用户误以为結果已按相关度排好。 | 1.3 | 小 |
| S-4 | **多词元查询增加「宽松匹配」选项**：`_fts_expr()`/短词元 LIKE 循环目前都是严格 AND。可以在筛选框旁已有的「合并同名资源」复选框附近，新增一个不默认勾选的「宽松匹配（任一词命中即可）」开关，命中时把 FTS 查询词之间的连接从默认 AND 改为显式 `OR`（`_fts_expr` 改造成可选分隔符参数），短词元 LIKE 分支同理改成 `OR` 拼接的 `WHERE` 子句，结果按匹配词数量排序兜底相关度。 | 1.3 | 中 |
| S-5 | **heimabo/0cili 的「继续搜索」轮次用完后给出更明确的「已到站点上限」提示**：目前 `continue_search()`（main_window.py L888-901）在 `_more_rounds` 耗尽时已经会提示「已翻到底：XXX 没有更多结果了」，这一点代码其实已经做了，调研确认无需改动——仅建议在 UI 文案里补充「（站点限制，非软件限制）」字样，降低用户对软件能力的误解，成本极低，顺带归入本次报告供参考。 | 1.2 | 小 |
| S-6 | **优先让 Bitsearch/SolidTorrents/Knaben 这类「无代理不可用」的通用源在无代理环境下自动降级为不参与，而不是每次都尝试并计入「已检测」**：`is_enabled()`（sources/__init__.py L28-29）目前只看配置开关，不看「当前是否配了代理」；可以在 `select()` 返回候选列表前，追加一个轻量判断：若源在其元数据里声明了「need_proxy=True」且 `cfg.get("proxy")` 为空，则从「全部源」默认聚合里排除（但仍允许用户在源下拉框里单独选中它），从而让 `self._pending`/状态栏的「源 n/N」计数更贴近「实际会尝试且可能出结果」的源数量，减少用户心理预期与真实结果数量的落差。需要给每个源补一个 `need_proxy` 声明属性（根据 README 的实测结论即可取值，不需要新探测逻辑）。 | 1.1 | 中 |

---

## 3. 优先级建议（个人单机工具视角）

**建议优先修**：

1. **S-2（主动提示未配代理的影响）**——零探测成本，纯粹是把已经写在 README 里但用户不会去读的事实，在用户真正困惑的时刻（搜索结果偏少）讲清楚。对解释「为什么来源少」这个用户已经明确反馈的痛点，性价比最高。
2. **S-6（无代理时自动把需要代理的通用源从默认聚合里摘掉）**——与 S-2 配合：S-2 是「告诉用户发生了什么」，S-6 是「让状态栏数字本身就诚实」，两者结合能直接消除当前「全部源显示 9 个，但不挂代理时实际只有 3 个真正出结果」这个落差感。
3. **S-1（区分「0 结果」与「网络不可达」）**——改动面比 S-2/S-6 大一些（需要在源基类加标志位透传），但这是从根上解决「用户毫无感知」问题的做法，建议紧随 S-2/S-6 之后做。

**可以之后再看**：

4. **S-3（短词元排序提示）**、**S-4（宽松匹配开关）**——都是真实存在的本地索引局限，但触发条件比较具体（S-3 需要查询恰好全是 2 字以内词元；S-4 需要用户输入了多个限定词却期望任一命中），影响面小于前三项，可以在前三项上线后根据实际反馈决定是否做。

**不建议现在投入**：

5. 不建议为了解决 1.5 节的「预算是否偏紧」去调大默认 `web_timeout`/`SRC_HARD_GRACE`——调研已经确认这不是当前召回率低的主要原因（真正卡住结果数量的是源可达性，不是超时秒数），盲目调大只会让「全部源」搜索在无代理环境下等待更久却依然 0 收获，体验更差。

---

## 结论摘要

核心根因有两个，且互相叠加：**(1)** 「全部源」聚合里默认启用的 9 个源中有 6 个（nyaa/dmhy/bitsearch/solid/knaben/yts）在用户未配置代理时根本连不通，真正通用且不挂代理就有结果的源只剩 Apibay、0cili、heimabo 这 3 个（`README.md` 已自行记录此实测结论，`config.py` 默认 `proxy=""` 印证了这是绝大多数用户的默认状态）；**(2)** 这些网络不可达的源，由于各自适配器内部用 `try/except` 把连接失败吞成了空列表再正常返回，`main_window.py` 的失败统计 `self._failed` 只能捕捉到真正抛异常或超时的源，导致用户在界面上完全看不到任何提示——结果数量变少，但看起来像是「正常搜索、没有更多结果」，而不是「六分之一的注册源其实一次都没真正尝试」。建议优先做 S-2（主动提示未配代理的影响）与 S-6（无代理时让这些源不计入默认聚合计数），用最小改动消除「用户毫无感知」这个当前最大的体验落差。