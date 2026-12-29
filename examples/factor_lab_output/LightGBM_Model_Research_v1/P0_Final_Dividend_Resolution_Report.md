# P0 Final Dividend Resolution Report

- generated_at: 2026-12-08T10:31:32
- phase: `P0_Final_Dividend_Resolution`
- p0_verdict: **PASS**
- dividend_benchmark_gate: **PASS**
- corporate_action_audit_gate: **CONDITIONAL**
- interface_gate: **PASS**
- forward_untouched: `True`

## H00300 接入

- 来源：中证官方 API `csindex-home/perf/index-perf`
- 覆盖：2004-12-31 ~ 2026-12-04（研究窗 close 完整）
- 第三方替代：False
- SH000300 覆盖：否

## 标签

- 正式基准 H00300 Close；旧 SH000300 标签仅诊断

## 公司行为

COST_V1 正确处理佣金/印花税/整手，但不处理现金分红与股本公司行为；持仓总收益不含持有期现金分红 → 与 H00300 全收益不同口径；已文档化修正方案，待裁决；本阶段不改冻结账本代码/产物

## Open Questions

- H00300 官方 Open 不完整；标签基准腿使用 Close——是否接受该冻结（与个股 Open 存在价格类型不对称）？
- COST_V1 不含现金分红：P3 比较前是否授权 COST_V1_CA 修正方案？
- ALSTM/MOM 正式比较延至 P3 并用 H00300；旧资格报告仅历史证据
- 伪 Excel URL 返回 HTML：是否还需人工从官网另存官方 xls 作双源校验？
