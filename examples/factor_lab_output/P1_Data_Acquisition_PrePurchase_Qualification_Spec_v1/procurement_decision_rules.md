# 采购决策规则

判定单位是「数据集 × 研究项目 × 供应商」。同一数据集对不同研究项目可以有不同结论。

## 1. 三个独立维度

| 维度 | 判定内容 | 取值 |
|---|---|---|
| 数据访问能力 `DATA_ACCESS` | 能否合法、稳定地取得和更新数据 | PASS / FAIL / UNKNOWN |
| 历史 PIT 资格 `HISTORICAL_PIT` | G1 至 G4 是否满足 | SAMPLE_PASS / PARTIAL / FAIL / UNKNOWN |
| 采购价值 `PROCUREMENT_VALUE` | G5：是否解决现有缺口，费用和授权是否合理 | PASS / FAIL / UNKNOWN |

三个维度分别记录，不能互相抵消。`SAMPLE_PASS` 只表示样本通过，不等于 `PIT_QUALIFIED`。

## 2. 五道核验门

- **G1 历史覆盖门**：覆盖目标研究项目在 `research_window_requirements.csv` 中的最低覆盖窗口。窗口为 `UNKNOWN` 的项目不能通过 G1。
- **G2 版本完整性门**：能还原任意 KT 当时存在的版本。
- **G3 时间真实性门**：各时间字段语义独立且有来源依据。
- **G4 官方交叉验证门**：样本与官方原文一致，反向抽查无遗漏。
- **G5 采购价值门**：数据解决了该项目的现有缺口；与已有资产不重复；费用、续期、许可和本地存储条款明确；费用在届时批准的预算内。预算目前为 `UNKNOWN`。

## 3. 决策结果

按以下顺序判定，命中即停止。

### REJECT

满足任一条件：

- `DATA_ACCESS` 为 FAIL。
- `HISTORICAL_PIT` 为 FAIL，即触发任一不通过条件。
- `PROCUREMENT_VALUE` 为 FAIL。
- 许可不允许用于目标研究。

### INSUFFICIENT_EVIDENCE

未命中 REJECT，且满足任一条件：

- 三个维度中任一为 UNKNOWN。
- 缺少字段字典、版本机制说明或样本。
- 目标研究窗口为 UNKNOWN。
- 不可验证样本超过 10%。

### CONDITIONAL

未命中以上两项，且 `HISTORICAL_PIT` 为 PARTIAL。PARTIAL 仅限于：

- 数据只覆盖目标窗口中的一个连续子区间，且该子区间内 G2 至 G4 全部通过；或
- 时间精度只有日期级，而目标项目可以接受保守映射后的日期级时间。

CONDITIONAL 必须写明可用子区间、精度限制和禁止用途。使用子区间需要研究方另行决定，不能自动修改已冻结的研究协议。

### ACCEPT_FOR_FURTHER_COMMERCIAL_EVALUATION

`DATA_ACCESS` 为 PASS，`HISTORICAL_PIT` 为 SAMPLE_PASS，`PROCUREMENT_VALUE` 为 PASS。

该结果只允许进入后续商业评估，不构成采购授权。

## 4. 专项规则

- A05 与 A06 分别出具结论。历史财报选股需要两者都通过。
- A01 的结论依赖 A04 的事件记录；A04 未通过时，A01 不能判为 SAMPLE_PASS。
- A04 区分三个层级：已核实单次公告的事后描述、相邻快照差异描述、完整历史事件研究。只有第三层对应本规则的 SAMPLE_PASS。
- B05 的行业成分和行业权重分别记录结果。只需要成分的项目可以单独验收成分。
- 当前六个数据集均没有供应商样本，按本规则现状全部为 `INSUFFICIENT_EVIDENCE`。
