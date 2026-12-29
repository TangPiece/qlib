# 供应商样本验收协议

本协议只规定未来如何验收供应商样本。本轮没有联系供应商，也没有获取任何新样本。执行本协议需要另行授权。文中数值门槛均为 `PROPOSED`。

`ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION` 只允许进入商业评估，不允许真实 API 测试、下载或试用数据。本协议本身也不构成上述授权。

## 1. 前置材料

供应商须先提供：

1. 字段字典，逐项说明每个时间字段的来源、精度和时区。盘中生效时间必须说明官方原始时间字符串、原始时区、标准化规则和对应公告版本如何保存。必须分别说明 `official_public_available_time`、`vendor_first_available_time`、`research_source_available_time` 和 `research_data_source_channel` 如何保存，不得把官方发布时间、供应商首次可得时间和实际研究数据源可得时间混为一个字段。供应商首次可得时间允许停留在日期级，不要求精确到小时或分钟；若供应商只能提供日期，须说明该日期的语义、时区或时区确认依据，以及同期证据如何保存。
2. 历史版本保存机制说明，包括是否会覆盖旧值。更正公告改变生效时间时，必须说明如何保留更正前后版本。
3. 按年份和宇宙统计的覆盖清单。
4. 更新频率和数据延迟说明。供应商须说明历史记录首次向客户提供的时间是否可核验；不能核验时必须明示。日期级首次可得证据可以接受，不因缺少时刻而视为不可核验。
5. 许可范围、本地存储和续期条款。

缺少字段字典或版本机制说明时，直接记 `INSUFFICIENT_EVIDENCE`。

## 2. 抽样

- 抽样清单由研究方生成，供应商不能自选样本。
- 使用固定随机种子，并在取得样本前冻结抽样清单。
- 按年份、交易所和事件类型分层。
- 同时做正向核对（从供应商记录查官方原文）和反向核对（从官方公告查供应商是否收录）。
- 必须包含已退市证券和历史早期年份。
- 窗口为 `UNKNOWN` 的候选研究不得为供应商验收补造窗口；该类项目不能进入样本验收统计。
- 需求性质为 `POTENTIAL_USE_NOT_CURRENT_REQUIREMENT` 的窗口不作为当前采购需求，也不进入当前样本验收的采购缺口统计。

| 数据集 | 正向样本 | 反向样本 | 锚点样本 |
|---|---|---|---|
| A01 | 窗口内全部定期调整；临时调整至少 10 次 | 官方公告 10 条 | 2026-11-27 中证 CSI300 调整 |
| A04 | 窗口内全部定期调整；临时调整至少 10 次 | 官方公告 10 条 | 2026-11-27 中证和国证公告 |
| A05 | 至少 100 个证券-报告期 | 官方首发公告 20 条 | 002682 2025 年报，2026-04-24 |
| A06 | 50 个修订事件 | 官方更正公告至少 50 条 | 002682 2026-04-30 更正 |
| A07 | 至少 60 个 ST 事件，实施和撤销各至少 25 个 | 官方风险警示公告 20 条 | 无既有锚点 |
| B05 | 每个分类版本至少 30 个变更事件；至少 12 个权重日期 | 官方分类变更 20 条 | 无既有锚点 |

锚点样本只用于检查流程，不计入随机样本的统计结论。

## 3. 核对步骤

1. **结构检查**：必需字段齐全，主键无重复。必需时间字段包含 `official_public_available_time`、`vendor_first_available_time`、`research_source_available_time`、`research_data_source_channel` 和 `available_time`。研究使用供应商数据时，还必须保存 `vendor_first_available_raw`、`vendor_date_semantics`、`vendor_timezone_basis`、`vendor_evidence_id` 和 `vendor_evidence_sha256`。B05 每条权重记录必须独立保存自身的 `research_data_source_channel`、`official_public_available_time`、`vendor_first_available_time`、`research_source_available_time`、`weight_available_time`、`time_evidence_class`、证据标识及哈希；权重使用供应商渠道时，还必须独立保存第 4.7 节供应商日期级原始证据字段。
2. **覆盖检查**：对照 `research_window_requirements.csv` 中目标项目的窗口。财报项目须分别统计 `HISTORICAL_VALUE_COVERAGE`、`HISTORICAL_DISCLOSURE_TIME_COVERAGE` 和 `HISTORICAL_FIRST_VERSION_COVERAGE`。`POTENTIAL_USE_NOT_CURRENT_REQUIREMENT` 窗口不纳入当前覆盖缺口。
3. **时间检查**：核对 `timestamp_semantics_matrix.csv` 的语义。`official_public_available_time` 不得早于官方公开规则允许的最早时刻。`available_time` 必须等于 `research_source_available_time`。若研究使用供应商数据，必须核验 `vendor_first_available_time`；没有该证据时，不得仅凭官方发布时间认定历史可得。供应商首次可得时间不要求精确到时刻；只有日期且同期证据完整时，按第 4.2.1 节映射。若 `available_time` 与 `publish_time` 全表相等，供应商须说明实际研究渠道和依据。B05 须分别核对成分生效、分类变更公布、`weight_date` 和 `weight_available_time`。B05 成分记录和权重记录即使属于同一指数、同一交易日，也必须分别核对其渠道、三个来源时间字段、证据等级和证据标识；不得因成分渠道为 `OFFICIAL` 而把权重也判定为 `OFFICIAL`。`INTRADAY` 事件必须核验 `effective_timestamp`，并按第 4.3、4.4、4.6 节与 KT 比较；标准化时间必须能回溯到官方原始时间证据。盘中生效时刻的精度要求不扩展为供应商首次可得时间必须精确到时刻。
4. **版本回放**：在每个事件前后各取一个 KT，检查回放结果是否等于当时已公布的版本。盘中事件必须按可追溯的 `effective_timestamp` 判断该 KT 是否已经生效，不能只用交易日日期。回放使用的可得时间必须是该记录实际研究数据源的 `research_source_available_time`。B05 权重回放必须使用该条权重记录自身的 `weight_available_time`。
5. **官方比对**：逐项比对官方原文中的数值、名单和时间。官方比对通过只证明与官方原文一致，不证明供应商记录在对应历史 KT 已经可得。
6. **差异归因**：每条差异记录原因，不能解释的差异计为不一致。
7. **A01 事件关联**：按第 8 节检查 `A01_EVENT_LINKAGE`。
8. **A05 与 A06 关联**：检查 A06 版本链是否从 A05 的 `first_version_id` 开始，并在每次修订前后回放。

## 4. 时间证据与日期级映射

研究协议中的 as-of 门控是：`available_time ≤ KT`，其中 `KT` 为交易日 `07:00 UTC`（即该交易日 `15:00 Asia/Shanghai`）。`available_time` 必须等于 `research_source_available_time`。日期级映射必须按此时点比较，不得把日期零点或当日开盘当作已经可用。

官方公告日期不等于研究系统当时已经能够取得数据，也不等于供应商当时已经提供对应记录。只有公告日期时，最多建立官方公开时间的保守代理，不能声称已经还原历史系统的真实取得时刻，也不能单独证明供应商数据当时可用。

必须区分三个时间，三者不能互相替代：

- `official_public_available_time`：官方原始信息公开时间。
- `vendor_first_available_time`：供应商首次提供该条记录的时间。
- `research_source_available_time`：研究实际使用的数据源首次可用时间。

按实际研究数据来源判定：

- 情形 A：研究使用供应商数据。必须证明供应商首次可得时间；没有证据时，不能仅凭官方发布时间认定该供应商数据具有历史 PIT 资格。`research_source_available_time` 取官方公开时间与供应商首次可得时间中的较晚者。供应商首次可得时间允许只有日期，不要求精确到时刻；日期级证据须按第 4.2.1 节转换后再与官方公开时间比较。
- 情形 B：研究直接使用官方原始数据。可以使用官方公开时间，但必须明确官方渠道就是该研究的实际数据来源，并保留相应的原始公告及可获取证据。
- 情形 C：实际研究数据来源无法证明。必须标记 `UNKNOWN` 或 `INSUFFICIENT_EVIDENCE`。

官方发布时间仍然是有效证据，但它证明的是官方公开时间，而不是供应商交付时间。

信息可得与事件生效是两件事。`available_time ≤ KT` 只说明该 KT 已经可以按实际研究数据源使用该信息；成分、ST 状态或行业归属是否已经切换，还须按 `effective_session` 和 `effective_timestamp` 判断。盘中比较使用的 `effective_timestamp` 必须能回溯到第 4.6 节的官方原始时间证据。两项必须同时满足，不能只满足其中一项就用于历史回放。

各数据集在日频 KT 上的信息可得门控：

- A01、A04、A07，以及 B05 行业成分：`available_time ≤ KT`，且 `available_time = research_source_available_time`。
- A05：使用首发版本自身的可信 `available_time ≤ KT`。
- A06：使用每个修订版本自身的可信 `available_time ≤ KT`。`revision_time` 只表示修订版本公开发布，即使与 `publish_time` 相同，也不能仅凭 `revision_time` 推断该修订在该 KT 已经可得。
- B05 行业权重：独立满足 `weight_available_time ≤ KT`，不得继承成分记录的 `available_time`。权重的可得时间同样按该条权重记录自身的实际数据渠道判定，不得因与成分同属同一指数、同一交易日而共用渠道或时间证据。
- 不得用 `retrieved_at` 代替任何历史可得时间。

### 4.1 证据等级

| time_evidence_class | 含义 | 能否用于历史 PIT |
|---|---|---|
| OFFICIAL_TIMESTAMP_VERIFIED | 官方渠道提供带时刻的发布时间，且已与原文核对。本等级只证明官方公开时间，可写入 `official_public_available_time`。不得声称已经还原研究系统实际取得数据的时刻，也不得单独证明供应商记录当时可用 | 仅当 `research_data_source_channel=OFFICIAL` 且已保留原始公告及可获取证据时，可以支持 `research_source_available_time`，但仍须按 KT 比较。研究使用供应商数据时，本等级不能单独通过 |
| OFFICIAL_DATE_ONLY_CONSERVATIVE | 官方只提供日期，按 4.2 保守映射为 `official_public_available_time` | 仅作为官方公开时间的保守代理，不能支持盘中研究。研究使用供应商数据时，不能单独通过 |
| VENDOR_FIRST_AVAILABLE_VERIFIED | 供应商提供当时的首次取得或首次交付时间，且该证据含可核验时刻，并有同期日志或等价证据。须同时保留官方发布时间和供应商首次可得时间，不得混为一个字段 | 研究使用供应商数据时可以，但 `research_source_available_time` 和 `available_time` 取官方公开时间与该时间中的较晚者，即不早于官方公开时间、也不早于供应商首次实际可得时间 |
| VENDOR_DATE_ONLY_CONSERVATIVE | 供应商同期证据只能证明首次可得日期，不能证明具体时刻。不要求小时或分钟。须按第 4.2.1 节把该日期保守映射为 `vendor_first_available_time`。不得因缺少时刻而丢弃该证据，也不得把该日期解释为当日零点或当日 KT | 日频研究在第 4.2.1 节条件全部满足时可以。`research_source_available_time` 和 `available_time` 取官方公开时间与映射后供应商首次可得时间中的较晚者。不能支持盘中研究 |
| RETRIEVAL_TIME_ONLY | 只有事后抓取、入库或历史回填时间，没有历史实际取得时间 | 不可以 |
| UNKNOWN | 无法确定来源，或无法证明实际研究数据来源在 KT 时已经可用 | 不可以 |

`RETRIEVAL_TIME_ONLY` 不得用于证明历史 PIT。抓取时间也不得当作官方生效时间。研究使用供应商数据但既没有 `VENDOR_FIRST_AVAILABLE_VERIFIED`、也没有第 4.2.1 节条件满足的 `VENDOR_DATE_ONLY_CONSERVATIVE` 时，即使官方发布时间已核验，该样本也不得记为历史 PIT 通过。供应商只缺少时刻、但日期级同期证据完整时，不得因此记为 `UNKNOWN`。

### 4.2 官方日期级保守映射

设官方发布日期为 `D`（`Asia/Shanghai`）。映射后的 `official_public_available_time` 取：`D` 之后第一个经确认交易日的 `07:00 UTC`，即该交易日的 KT。必须使用经确认的目标市场交易日历。交易日历覆盖不足、节假日或交易日状态无法确认时，不得自行推算下一交易日，映射结果标记为 `UNKNOWN`，该样本不得用于历史 PIT 通过判定。

日期级映射先得到官方公开时间，不自动得到 `available_time`。`available_time` 仍须按第 4 节三种情形由实际研究数据渠道确定。官方发布日期的映射结果不得直接复制为 `vendor_first_available_time`。

| 情形 | 处理 |
|---|---|
| 官方只给公告日期，没有具体时刻 | 按上式映射为 `official_public_available_time`，证据等级为 `OFFICIAL_DATE_ONLY_CONSERVATIVE` |
| `D` 是交易日 | 官方信息最早在 `D` 的下一个交易日 KT 公开可得；`D` 当日 KT 不可用。因为日期级记录不能证明信息在 `D` 日 `07:00 UTC` 之前已经公开 |
| `D` 是非交易日 | 官方信息最早在 `D` 之后第一个交易日的 KT 公开可得 |
| 已知收盘后发布但没有具体时刻 | 同样适用上式，不得提前到 `D` 当日 KT |
| 有官方时刻 | 不使用日期级映射。`official_public_available_time` 不早于该官方时刻；若该时刻晚于某交易日 KT，则该 KT 对官方渠道不可用 |
| 研究直接使用官方原始渠道 | 在已记录官方渠道为实际研究来源并保留原始公告及可获取证据后，`available_time` 可取 `official_public_available_time` |
| 实际研究来源无法证明 | `research_data_source_channel=UNKNOWN`，`available_time=UNKNOWN`，结论为 `INSUFFICIENT_EVIDENCE` |

### 4.2.1 供应商日期级首次可得时间保守映射

本节只处理供应商首次可得时间。供应商日期与官方发布日期是两类证据，不得互相复制。本规则不要求供应商提供小时或分钟级时刻。

设供应商同期证据给出的首次可得日期为 `V`。映射前必须同时保存：

1. `vendor_first_available_raw`：供应商原始日期字符串。
2. `vendor_date_semantics`：该日期表示首次向研究系统提供该条记录。
3. `vendor_timezone_basis`：该日期对应的时区或时区确认依据。
4. `vendor_evidence_id`：同期证据标识。
5. `vendor_evidence_sha256`：同期证据哈希。

只有日期且没有时刻时，不得解释为当日零点，也不得解释为当日 KT。不得用当前抓取时间冒充历史首次交付时间。不得把官方发布日期或其映射结果直接写入 `vendor_first_available_time`。

只有在日期语义、时区和目标市场交易日历均可确认时，才允许使用保守映射：`vendor_first_available_time` 取 `V` 之后第一个经确认交易日的 `07:00 UTC`。交易日历覆盖不足、节假日或交易日状态无法确认时，不得自行推算下一交易日。日期语义、时区或交易日历任一条件无法确认时，记 `UNKNOWN`。

| 情形 | 处理 |
|---|---|
| 供应商同期证据证明首次可得日期 `V`，没有具体时刻 | 按上式映射，证据等级为 `VENDOR_DATE_ONLY_CONSERVATIVE`。不因缺少时刻而丢弃该证据 |
| `V` 是交易日 | 供应商记录最早在 `V` 的下一个交易日 KT 对供应商渠道可得；`V` 当日 KT 不可用 |
| `V` 是非交易日 | 供应商记录最早在 `V` 之后第一个交易日的 KT 可得 |
| 供应商同期证据含可核验时刻 | 不使用日期级映射，记 `VENDOR_FIRST_AVAILABLE_VERIFIED`。`vendor_first_available_time` 不早于该时刻 |
| 供应商只提供历史回填数据，没有历史实际取得时间 | 记 `RETRIEVAL_TIME_ONLY` 或 `UNKNOWN`。即使能对应官方发布日期，也不能把官方公开时间写成该供应商记录的 `available_time` |
| 日期语义、时区或交易日历无法确认 | `vendor_first_available_time=UNKNOWN`，该样本不得用于历史 PIT 通过判定 |
| 把官方发布日期映射结果复制为供应商首次可得时间 | 不得通过。两个时间必须分别保留 |

映射后的 `vendor_first_available_time` 仍须与 `official_public_available_time` 分别保留。研究使用供应商数据时，`available_time` 取官方公开时间与该映射后供应商时间中的较晚者。B05 权重记录的供应商日期级证据必须独立保存和独立映射，不得继承成分记录的 `V`、原始字符串或证据哈希。

该映射是供应商首次可得时间的保守代理，不代表还原了供应商历史真实交付时刻。日期级供应商证据不能支持盘中事件研究，也不能把缺少时刻的盘中生效事件补成 `INTRADAY` 可用记录。

与既有研究 KT 的比较方式：

- 判定式固定为实际研究数据源的 `available_time ≤ KT`。
- 映射结果落在某交易日 `07:00 UTC` 整点时，该 KT 可以使用该信息，但仍须满足对应渠道的证据要求。
- 禁止把日期级 `D` 或 `V` 映射为当日 `00:00`、当日开盘或当日 `07:00 UTC`。
- `weight_available_time` 使用同一套渠道判定、映射和比较规则，不得用 `weight_date` 代替，也不得继承成分记录的 `available_time`。

官方日期级映射是官方公开时间的保守代理，不代表还原了历史系统的真实取得时刻，也不代表供应商当时已经交付。日期级数据不能支持盘中事件研究。日期级证据也不能把缺少时刻的盘中生效事件补成 `INTRADAY` 可用记录。

### 4.3 生效时段

- `BEFORE_OPEN`：生效日开盘前已生效。日级时段语义继续保留，不要求另填 `effective_timestamp`。若原文给出了生效时间字符串，仍须保存 `effective_timestamp_raw`。
- `AFTER_CLOSE`：生效日收盘后才生效；该日收盘前不得使用新生效名单、状态或行业归属。日级时段语义继续保留，不要求另填 `effective_timestamp`。若原文给出了生效时间字符串，仍须保存 `effective_timestamp_raw`。
- `INTRADAY`：必须有经官方原文核验的 `effective_timestamp`，且该字段同时包含日期、时刻和时区。只有 `effective_time` 日期或只有 `effective_session=INTRADAY`，不得用于 PIT。标准化时刻必须能按第 4.6 节回溯到官方原始证据。本条只约束官方盘中生效时刻，不要求供应商首次可得时间精确到时刻。
- `UNKNOWN`：不得用于 PIT。
- 不得用编制规则惯例代替公告原文中的生效时段或盘中时刻。
- 官方只给出生效日期、未给出盘中时刻时，不得把该事件标成可用于 PIT 的 `INTRADAY`。

### 4.4 盘中生效时刻与 KT 比较

当前既有研究窗口均为日频研究，as-of 时点取该交易日 KT，即 `15:00 Asia/Shanghai`（`07:00 UTC`）。盘中事件不得只用 `effective_time` 日期比较。

设生效日为交易日 `D`，`effective_timestamp` 已按第 4.6 节由官方原始证据标准化，并可与 KT 比较：

| 情形 | 与当日 KT 的关系 |
|---|---|
| `effective_timestamp` 为 `D` 日 `13:30 Asia/Shanghai` | `13:30 < 15:00`，该事件在 `D` 日 KT 已经生效 |
| `effective_timestamp` 为 `D` 日 `15:00 Asia/Shanghai` | 等于当日 KT，按 `effective_timestamp ≤ KT` 视为该 KT 已经生效 |
| `effective_timestamp` 为 `D` 日 `15:30 Asia/Shanghai` | `15:30 > 15:00`，该事件在 `D` 日 KT 尚未生效 |
| 只有 `effective_time=D` 且 `effective_session=INTRADAY`，没有 `effective_timestamp` | 不得用于 PIT |
| `effective_session=UNKNOWN` | 不得用于 PIT |
| 只有转换后的 `effective_timestamp`，缺少官方原始时间证据 | 不得用于 PIT |
| `effective_timezone_raw=UNKNOWN` 或精确时刻无法确认 | 不得用于 PIT |

判定式：

1. 信息门控仍为实际研究数据源的 `available_time ≤ KT`。
2. 盘中生效门控为 `effective_timestamp ≤ KT`。两项必须同时满足，该 KT 才能使用新生效名单、状态或行业归属。
3. 禁止把 `13:30` 和 `15:30` 都记成同一个交易日日期后视为相同事件。
4. 若未来出现盘中研究，as-of 时点改为该研究自己的盘中时刻 `T`，比较式改为 `available_time ≤ T` 且 `effective_timestamp ≤ T`。日频导出的 `membership_start`、`membership_end`、`state_start`、`state_end` 不能代替该比较。
5. `BEFORE_OPEN` 和 `AFTER_CLOSE` 继续按第 4.3 节日级时段语义执行，不改用盘中时刻规则。
6. 与 KT 比较的必须是可追溯到官方原文的标准化 `effective_timestamp`，不能使用 `retrieved_at`。

### 4.5 日频成分和状态区间的导出

当前 P1 研究窗口按日频 KT 回放。`membership_start`、`membership_end`、`state_start`、`state_end` 仍保存为交易日，但必须能由生效事件唯一导出。`INTRADAY` 导出所用的 `effective_timestamp` 必须能按第 4.6 节回溯到官方原始生效时间。

调入、划入或 ST 实施，生效日为 `D`：

| 生效情形 | 日频起点 |
|---|---|
| `BEFORE_OPEN` | `D` |
| `INTRADAY` 且 `effective_timestamp ≤` `D` 日 KT | `D` |
| `INTRADAY` 且 `effective_timestamp >` `D` 日 KT | `D` 的下一交易日 |
| `AFTER_CLOSE` | `D` 的下一交易日 |
| `INTRADAY` 但缺少官方核验的 `effective_timestamp` | 不能导出，不得用于 PIT |
| `INTRADAY` 但缺少可追溯的官方原始时间证据 | 不能导出，不得用于 PIT |
| `UNKNOWN` | 不能导出，不得用于 PIT |

调出、划出或 ST 撤销，生效日为 `D`：

| 生效情形 | 日频终点（仍有效的最后一个交易日） |
|---|---|
| `BEFORE_OPEN` | `D` 的上一交易日 |
| `INTRADAY` 且 `effective_timestamp ≤` `D` 日 KT | `D` 的上一交易日 |
| `INTRADAY` 且 `effective_timestamp >` `D` 日 KT | `D` |
| `AFTER_CLOSE` | `D` |
| `INTRADAY` 但缺少官方核验的 `effective_timestamp` | 不能导出，不得用于 PIT |
| `INTRADAY` 但缺少可追溯的官方原始时间证据 | 不能导出，不得用于 PIT |
| `UNKNOWN` | 不能导出，不得用于 PIT |

同一生效日上，`13:30` 调入与 `15:30` 调入必须导出不同的日频起点；`13:30` 调出与 `15:30` 调出必须导出不同的日频终点。

### 4.6 官方原始时间证据链

标准化后的 `effective_timestamp` 只用于比较，不能代替官方原文。`INTRADAY` 事件必须同时保存：

| 字段 | 用途 |
|---|---|
| `effective_timestamp_raw` | 官方原文中的原始时间字符串，按原文保存 |
| `effective_timezone_raw` | 原文使用的时区；无法确认时为 `UNKNOWN` |
| `effective_timestamp` | 标准化后的带时区时间戳 |
| `timestamp_normalization_method` | 时区转换及标准化规则，须能复算 |
| `source_document_id` | 对应官方原文标识；A04 可用 `announcement_text_or_uri` 作为等价标识 |
| `source_document_sha256` | 对应官方原文的完整性校验；A04 的 `document_sha256` 为等价字段 |
| `source_revision_id` | 对应公告版本或更正版本 |

审计规则：

1. 不能只保存转换后的时间戳而丢失原始证据。
2. 不能把抓取时间当成官方生效时间。
3. 更正公告改变生效时间时，必须保留更正前后版本，不得覆盖原始记录。
4. 无法确认原始时区或精确时刻时，必须标为 `UNKNOWN`，不得用于盘中 PIT 判定。
5. 原文未载明时区时，不得无依据默认填入 `Asia/Shanghai`。
6. `timestamp_normalization_method` 缺失或不可复算时，标准化时间不得用于盘中 PIT。
7. 原文哈希缺失或与已保存原文不符时，该盘中时间不得用于 PIT。

本条只补齐未来供应商验收所需的证据字段，不授权新增采集系统。

### 4.7 供应商日期级原始证据链

标准化后的 `vendor_first_available_time` 只用于比较，不能代替供应商同期证据。研究使用供应商数据且该证据为日期级时，必须同时保存第 4.2.1 节列出的五个原始证据字段。不要求这些证据精确到小时或分钟。

审计规则：

1. 不能只保存转换后的 `vendor_first_available_time` 而丢失供应商原始日期字符串。
2. 不能把官方发布日期、官方原文哈希或 `retrieved_at` 当作供应商同期证据。
3. 同期证据哈希缺失或与已保存证据不符时，该供应商首次可得时间不得用于历史 PIT。
4. B05 每条权重记录必须独立保存本节证据，不得继承成分记录的同期证据。

## 5. 记录

每条样本记录：样本编号、数据集、抽样层、供应商值、官方值、官方文档标识、文档 SHA256、各时间字段、`research_data_source_channel`、`official_public_available_time`、`vendor_first_available_time`、`research_source_available_time`、`available_time`、`time_evidence_class`、比对结果、差异原因、核对人。研究使用供应商数据时，还必须记录 `vendor_first_available_raw`、`vendor_date_semantics`、`vendor_timezone_basis`、`vendor_evidence_id` 和 `vendor_evidence_sha256`。`INTRADAY` 事件还必须记录 `effective_timestamp`、`effective_timestamp_raw`、`effective_timezone_raw`、`timestamp_normalization_method`、`source_document_id`、`source_document_sha256` 和 `source_revision_id`。

B05 每条权重记录必须独立保存：`research_data_source_channel`、`official_public_available_time`、`vendor_first_available_time`、`research_source_available_time`、`weight_available_time`、`time_evidence_class`、对应的证据标识及哈希。权重使用供应商渠道时，还必须独立保存第 4.7 节五个原始证据字段。成分记录和权重记录即使属于同一个指数、同一个交易日，也不能默认共用渠道或时间证据。

## 6. 统计分母

每组正向样本和反向样本分别统计：

- `N_SELECTED`：抽样总数。
- `N_VERIFIABLE`：可验证样本数。
- `N_UNVERIFIABLE`：不可验证样本数。
- `N_MATCHED`：完全一致样本数。
- `N_MISMATCHED`：不一致样本数。

恒等式：`N_SELECTED = N_VERIFIABLE + N_UNVERIFIABLE`；`N_VERIFIABLE = N_MATCHED + N_MISMATCHED`。

- 一致率 = `N_MATCHED / N_SELECTED`（正向样本）。
- 召回率 = `N_MATCHED / N_SELECTED`（反向样本）。
- 不可验证样本保留在分母中，不计为一致，也不得从分母中剔除后再宣称 100% 通过。
- 10% 是证据充分性门槛，不是允许 10% 错误的容忍度。
- 覆盖率、一致率和召回率使用各自定义的分母，不得混用。

判定顺序：

1. `N_MISMATCHED > 0`：该项 FAIL。
2. `N_UNVERIFIABLE / N_SELECTED > 10%`：`INSUFFICIENT_EVIDENCE`。
3. `N_UNVERIFIABLE > 0`：一致率或召回率不可能达到 100%，该项不得记为通过，结论为 `INSUFFICIENT_EVIDENCE`。
4. `N_SELECTED > 0` 且 `N_MATCHED = N_SELECTED` 且 `N_UNVERIFIABLE = 0` 且 `N_MISMATCHED = 0`：该项在 100% 门槛上通过。

例如抽取 100 条，90 条可验证且全部正确、10 条无法取得官方原文：一致率为 `90/100`，不是 100%；不可验证比例为 10%，未超过 10%，但因仍有不可验证样本，结论为 `INSUFFICIENT_EVIDENCE`，不能通过。

A06 的官方修订事件召回率同样以反向样本的 `N_SELECTED` 为分母。若有官方事件无法核验，这些事件计入 `N_UNVERIFIABLE`，召回率不得改用 `N_VERIFIABLE` 计算后再宣称 100%。

研究使用供应商数据但缺少供应商首次可得时间证据的样本，计入不可验证，不得因官方原文一致而改记为通过。供应商只提供日期、且第 4.2.1 节条件全部满足的样本，不得仅因缺少时刻而计入不可验证。

## 7. 判定

- 每个数据集独立判定。
- A05 的首发科目值、首次披露时间、首次可得时间分别判定，三项各自使用第 6 节分母。首次可得时间按实际研究数据渠道判定，不得把官方发布时间直接当作供应商数据的首次可得时间。
- A06 独立判定，不沿用 A05 的结论。
- B05 的行业成分和行业权重分别判定。权重记录必须按自身渠道和时间证据判定，不得沿用成分记录的渠道或可得时间。
- 任一硬性条件不通过即该数据集不通过。
- 官方原文无法取得的样本记为不可验证，按第 6 节处理。
- 样本通过只说明样本范围内满足条件，不等于全量数据获得 PIT 资格。
- `SAMPLE_PASS` 不等于 `PIT_QUALIFIED`。

## 8. A01 与 A04 的事件关联

`A01_EVENT_LINKAGE` 取值为 `PASS` / `FAIL` / `UNKNOWN`。

检查内容：

1. 每个 `membership_start` 必须对应一条 A04 调入事件；每个已结束的 `membership_end` 必须对应一条 A04 调出事件。
2. 成分区间起止日必须与对应事件的 `effective_time`、`effective_session` 一致；若为 `INTRADAY`，还必须与可追溯的 `effective_timestamp` 及第 4.5 节日频回放规则一致。
3. `AFTER_CLOSE` 生效的名单不得应用到该生效日收盘前。
4. `INTRADAY` 事件必须保存经官方原文核验的 `effective_timestamp`，并保存第 4.6 节原始时间证据链。缺少标准化时刻或原始证据，或只用交易日日期回放盘中事件，记 `FAIL`。
5. 日频研究在生效日 `D` 的 KT 回放时：`13:30` 生效的新名单必须已经切换；`15:30` 生效的新名单不得在该日 KT 使用。二者不得得到相同的日频区间。回放时还必须满足该记录实际研究数据源的 `available_time ≤ KT`。
6. 若回放对象是盘中研究，必须直接比较 as-of 时刻与可追溯的 `effective_timestamp`，不得只使用日频 `membership_start` 和 `membership_end`。
7. 临时调整必须单独标识，不得并入定期调整后假装只有月末变化。
8. 窗口起点成分必须能由窗口开始前最近一次已生效调整解释。
9. 没有独立官方调整事件、却出现成分变化的区间，记 `FAIL`。
10. 官方事件原文无法取得、因而无法判断是否关联，或官方只给出生效日期、无法判断盘中时刻，或原始时区无法确认时，记 `UNKNOWN`。研究使用供应商数据但无法证明该供应商记录在对应 KT 已经可得时，同样记 `UNKNOWN`。供应商只有日期且第 4.2.1 节条件全部满足时，不得仅因缺少时刻而记 `UNKNOWN`。
11. 更正公告改变生效时间时，回放必须能区分更正前后版本；只保留最终转换值记 `FAIL`。

A04 未通过，或 `A01_EVENT_LINKAGE` 不是 `PASS` 时，A01 不能判为 `SAMPLE_PASS`。A04 的事件记录必须能够支持 A01 的历史成分版本回放，包括盘中生效事件及其原始时间证据链。
