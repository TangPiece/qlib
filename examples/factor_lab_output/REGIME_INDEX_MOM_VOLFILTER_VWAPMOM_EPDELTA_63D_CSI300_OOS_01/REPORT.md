# REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01

## 冻结规格摘要
- 候选名: REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_TOP10_EW
- A: EP_Qlib_Delta（EP 分数 Top10 等权；宇宙=CSI300 PIT ∩ 未停牌 ∩ 有限 EP）
- B: `$vwap / Ref($vwap, 21) - 1`（与原 REGIME 包相同）
- Regime: mom>0 且 vol63<vol252 → 下一期 B，否则 A；窗口缺失 → A
- 宇宙/窗口: CSI300 PIT；OOS 2023-01-03~2026-12-15
- COST_V1: T Close / T+1 Open；Top10 EW；21 日调仓；100k/200k；整手 100
- 执行账本复用原 REGIME 包；不写 mlruns；不加控制台列表
- Paper=NO；Live=NO；Forward 未改（见 gate.forward_unchanged）

## Gate 标准（机械，对齐原 REGIME 包）
- S1/S2 annual_net_excess_100k/200k >0.10
- S3/S4 2025 yearly_net_excess >0
- S5/S6 sharpe≥0.20
- S7–S12 执行与基准完整性
- S13 n_rebalance≥40；S14 n_daily_returns=956；S15 2025 n_days=243
- S16 两档报告均生成；S17 regime 决策字段完整；S18 Forward 未改

## Gate 结果（机械填写）
- status: PASS
- veto_reasons: []
- checks: {"S1": true, "S2": true, "S3": true, "S4": true, "S5": true, "S6": true, "S7": true, "S8": true, "S9": true, "S10": true, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true, "S17": true, "S18": true}

## 关键数字
- annual_net_excess_100k: 0.204186
- annual_net_excess_200k: 0.187860
- 原 REGIME annual_net_excess_100k: 0.187502
- 原 REGIME annual_net_excess_200k: 0.183091
- sharpe_100k: 0.934021
- sharpe_200k: 0.854673
- switch_count: 12
- a_periods: 34
- b_periods: 12
- n_rebalance_days: 46
- n_daily_returns: 956
- A_period_return/excess: 0.562112 / 0.547657
- B_period_return/excess: 0.323994 / 0.312019
- yearly_net_excess_100k: {"2023": 0.07629449049683601, "2024": 0.2191117813569925, "2025": 0.4963858214998895, "2026": 0.11517177466095696}
- yearly_net_excess_200k: {"2023": 0.07479696963889959, "2024": 0.1940607548469857, "2025": 0.44074152025299096, "2026": 0.11536418860718911}
- forward_unchanged: True

## 缺口
- announcement_alignment: 不可验证（标 UNVERIFIED）
- 本包是替换 A 的 OOS 试验，不自动取代原 REGIME，也不进入 Paper/Live
