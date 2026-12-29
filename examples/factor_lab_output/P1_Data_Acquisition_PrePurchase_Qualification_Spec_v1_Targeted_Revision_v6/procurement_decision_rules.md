# 采购决策规则

判定单位是「数据集 × 研究项目 × 供应商」。同一数据集对不同研究项目可以有不同结论。B05 的行业成分和行业权重可以有不同结论，不能强制捆绑。

## 1. 三个独立维度

| 维度 | 判定内容 | 取值 |
|---|---|---|
| 数据访问能力 `DATA_ACCESS` | 能否合法、稳定地取得和更新数据 | PASS / FAIL / UNKNOWN |
| 历史 PIT 资格 `HISTORICAL_PIT` | G1 至 G4 是否满足 | SAMPLE_PASS / PARTIAL / FAIL / UNKNOWN |
| 采购价值 `PROCUREMENT_VALUE` | G5：是否解决现有缺口，费用和授权是否合理 | PASS / FAIL / UNKNOWN |

三个维度分别记录，不能互相抵消。`SAMPLE_PASS` 只表示样本通过，不等于 `PIT_QUALIFIED`。

## 2. 五道核验门

- **G1 历史覆盖门**：覆盖目标研究项目在 `research_window_requirements.csv` 中的最低覆盖窗口。窗口为 `UNKNOWN` 的项目不能通过 G1，也不得为验收补造窗口。需求性质为 `POTENTIAL_USE_NOT_CURRENT_REQUIREMENT` 的窗口不构成当前覆盖缺口。当前 B05 正式验收分母只包含已确认的正式研究需求。CSI1000 D4 不参与当前覆盖率、采购缺口、供应商验收和采购价值判断。只有未来独立冻结 D4 研究协议后，才能启用 CSI1000 证券-交易日分母。财报覆盖须同时满足 `HISTORICAL_VALUE_COVERAGE`、`HISTORICAL_DISCLOSURE_TIME_COVERAGE` 和 `HISTORICAL_FIRST_VERSION_COVERAGE`。报告期数值存在，不等于历史披露时间或首发版本可以恢复。B05 若未来独立冻结 CSI1000 的 D4 行业暴露诊断，必须按 CSI1000 宇宙验收，不得改用 CSI300 宇宙或 CSI300 分母。
- **G2 版本完整性门**：能还原任意 KT 当时存在的版本，而不能只证明最终版本正确。盘中生效事件必须用可追溯的 `effective_timestamp` 与该 KT 比较，不能只用交易日日期。日频研究的 `membership_start`、`membership_end`、`state_start`、`state_end` 必须能按 `vendor_sample_validation_protocol.md` 第 4.5 节由生效事件导出。更正公告改变生效时间时，必须能还原更正前后版本。任意 KT 回放还必须证明当时实际研究数据源已经可得：A01、A04、A07 及 B05 成分须满足 `available_time ≤ KT`，且 `available_time = research_source_available_time`；A05、A06 须使用该版本自身的可信 `available_time ≤ KT`；B05 权重须独立满足 `weight_available_time ≤ KT`，不得继承成分 `available_time`。每条 B05 权重记录必须按自身渠道和时间证据回放，不得因与成分同属同一指数、同一交易日而共用渠道或时间证据。信息可得门控与实际生效门控必须同时满足。研究使用供应商数据时，不得仅凭官方公开时间通过本门。供应商首次可得时间允许停留在日期级，不要求精确到时刻。
- **G3 时间真实性门**：各时间字段语义独立且有来源依据。必须分别保存 `official_public_available_time`、`vendor_first_available_time` 和 `research_source_available_time`，并记录 `research_data_source_channel`。三者不能互相替代。`RETRIEVAL_TIME_ONLY` 和 `UNKNOWN` 不能通过。官方日期级记录只能按官方保守映射得到官方公开时间代理，不能声称已还原历史真实取得时刻，也不能单独证明供应商记录当时可用。官方日期级映射必须使用经确认的目标市场交易日历；交易日历覆盖不足或日期状态无法确认时，必须标记 `UNKNOWN`，不得自行推算。官方发布时间只证明官方信息何时公开。研究使用供应商数据时，必须有经验证的供应商首次可得时间；没有该证据时，不能仅凭官方发布时间认定该供应商数据具有历史 PIT 资格。供应商首次可得时间不要求精确到小时或分钟。供应商只提供日期时，必须有供应商自身的同期证据，并保存原始日期字符串、日期语义、时区或时区确认依据、同期证据标识及哈希；不得把该日期解释为当日零点或当日 KT；只有在日期语义、时区和目标市场交易日历均可确认时，才允许映射为该日期之后第一个经确认交易日的 `07:00 UTC`；任一条件无法确认时记 `UNKNOWN`。不得因缺少时刻而一律丢弃日期级供应商证据。映射后的供应商时间仍须与官方公开时间分别保留，供应商日期映射不能由官方发布日期映射结果直接复制产生。研究直接使用官方原始渠道时，必须明确官方渠道就是实际研究数据来源，并保留原始公告及可获取证据。实际研究来源无法证明时，记 `UNKNOWN` 或 `INSUFFICIENT_EVIDENCE`。有经验证的供应商首次可得时间时，须同时保留官方发布时间和供应商首次可得时间，`available_time` 取二者中的较晚者。`revision_time` 不能代替修订版本的 `available_time`。`INTRADAY` 事件缺少官方核验的 `effective_timestamp` 时，不能通过本门。日期级证据不能支持盘中生效判定。标准化 `effective_timestamp` 必须能回溯到 `effective_timestamp_raw`、`effective_timezone_raw`、`timestamp_normalization_method`、官方原文标识、原文哈希和公告/更正版本。只保存转换后时间戳、把抓取时间当成官方生效时间、或官方原始时区/精确时刻无法确认时，不能通过本门。B05 每条权重记录必须独立保存自身的 `research_data_source_channel`、`official_public_available_time`、`vendor_first_available_time`、`research_source_available_time`、`weight_available_time`、`time_evidence_class` 以及证据标识及哈希；`weight_available_time` 必须等于该权重记录自身的 `research_source_available_time`。行业成分来自官方、行业权重来自供应商时，必须允许成分为 `OFFICIAL`、权重为 `VENDOR`，不能以数据集级渠道统一代替记录级渠道。
- **G4 官方交叉验证门**：样本与官方原文一致，反向抽查无遗漏。一致率和召回率以 `N_SELECTED` 为分母，不可验证样本保留在分母中。官方比对通过不等于供应商记录在历史 KT 已经可得。
- **G5 采购价值门**：数据解决了该项目的现有缺口；与已有资产不重复；费用、续期、许可和本地存储条款明确；费用在届时批准的预算内。预算目前为 `UNKNOWN`。潜在用途不构成当前缺口。

## 3. 决策结果

按以下顺序判定，命中即停止。

### REJECT

满足任一条件：

- `DATA_ACCESS` 为 FAIL。
- `HISTORICAL_PIT` 为 FAIL，即触发任一不通过条件。
- `PROCUREMENT_VALUE` 为 FAIL。
- 许可不允许用于目标研究。
- `A01_EVENT_LINKAGE` 为 FAIL。

### INSUFFICIENT_EVIDENCE

未命中 REJECT，且满足任一条件：

- 三个维度中任一为 UNKNOWN。
- 缺少字段字典、版本机制说明或样本。
- 目标研究窗口为 UNKNOWN。
- 样本一致率或召回率的分母中仍有不可验证样本。不可验证比例超过 10% 时，直接记本结论；未超过 10% 但 `N_UNVERIFIABLE > 0` 时，同样不得记为通过。
- `A01_EVENT_LINKAGE` 为 UNKNOWN。
- 目标窗口的 `PIT_USABILITY` 为 `BLOCKED_PIT_DATA`。该状态沿用既有结论，采购规划不能将其改写为可恢复；如供应商声称提供新证据，须另行审查，本规则不自动改判。
- 目标样本中存在 `INTRADAY` 事件，但官方原文无法提供可核验的盘中生效时刻。
- 目标样本中存在 `INTRADAY` 事件，但标准化时刻无法回溯到官方原始时间字符串、原始时区、标准化规则或对应公告版本。
- 研究使用供应商数据，但缺少该供应商记录的首次可得时间证据。供应商只提供日期且日期级同期证据完整时，不得仅因缺少时刻记本结论。
- 研究使用供应商数据，但供应商日期级证据缺少原始日期字符串、日期语义、时区或时区确认依据、同期证据标识或哈希。
- 供应商日期语义、时区或目标市场交易日历无法确认。
- 实际研究数据来源无法证明，因而不能确定 `research_source_available_time`。
- B05 权重记录未独立保存自身渠道、三个来源时间字段、`weight_available_time`、证据等级或证据标识及哈希，或因与成分同属同一指数、同一交易日而共用渠道或时间证据。

### CONDITIONAL

未命中以上两项，且 `HISTORICAL_PIT` 为 PARTIAL。PARTIAL 仅限于：

- 数据只覆盖目标窗口中的一个连续子区间，且该子区间内 G2 至 G4 全部通过；或
- 时间精度只有日期级，而目标项目可以接受保守映射后的日期级时间，且该日期级时间已经按实际研究数据渠道完成可得时间判定。供应商日期级首次可得时间不要求精确到时刻；日期级供应商证据经第 4.2.1 节映射后，可以构成日频研究的渠道证据。

CONDITIONAL 必须写明可用子区间、精度限制和禁止用途。使用子区间需要研究方另行决定，不能自动修改已冻结的研究协议。日期级 CONDITIONAL 不能覆盖 `INTRADAY` 事件；盘中事件仍须有可追溯的 `effective_timestamp`。研究使用供应商数据时，日期级官方公开时间不能单独构成 CONDITIONAL 通过依据。

### ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION

`DATA_ACCESS` 为 PASS，`HISTORICAL_PIT` 为 SAMPLE_PASS，`PROCUREMENT_VALUE` 为 PASS。

该结果只允许进入后续商业评估，不构成采购授权，也不允许真实 API 测试、下载或试用数据，除非另行授权。

`ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION ≠ PURCHASE_AUTHORIZED`。

## 4. 专项规则

- A05 与 A06 分别出具结论。历史财报选股需要两者都通过。
- A01 的结论依赖 A04 的事件记录；A04 未通过或 `A01_EVENT_LINKAGE` 不为 PASS 时，A01 不能判为 SAMPLE_PASS。盘中调整必须能按可追溯的 `effective_timestamp` 回放 A01 成分区间。
- A04 区分三个层级：已核实单次公告的事后描述、相邻快照差异描述、完整历史事件研究。只有第三层对应本规则的 SAMPLE_PASS。
- A07 中需求性质为 `POTENTIAL_USE_NOT_CURRENT_REQUIREMENT` 的窗口不作为当前采购需求。A07 可以独立评估，但取得 ST 数据不能解除 399101 研究因成分 PIT FAIL 造成的阻塞。
- B05 的行业成分和行业权重分别记录结果。只需要成分的项目可以单独验收成分。每条权重记录必须独立填写自身渠道、三个来源时间字段、`weight_available_time`、证据等级和证据标识及哈希；成分与权重不得因同属同一指数、同一交易日而共享渠道或时间证据。当前行业归属覆盖率的分母只按已确认正式研究需求的既有口径执行，不得改用其他分母后宣称达到 99%。CSI1000 D4 不进入当前 G1 分母。`DeepSeek_CSI1000_LGBM_N20M20_v2` 对应研究项目为 `CSI1000 历史成分选股研究`，宇宙为 CSI1000。该策略冻结规格不使用行业字段，B05 不是其当前正式需求。D4 行业暴露诊断未发现独立冻结研究包，需求性质为 `POTENTIAL_USE_NOT_CURRENT_REQUIREMENT`，不构成当前采购缺口。D4 不可计算不影响该策略可运行性，也不把整个研究包记为不可用。只有未来独立冻结 D4 后，才启用 CSI1000 证券-交易日分母。
- 当前六个数据集均没有供应商样本，按本规则现状全部为 `INSUFFICIENT_EVIDENCE`。
