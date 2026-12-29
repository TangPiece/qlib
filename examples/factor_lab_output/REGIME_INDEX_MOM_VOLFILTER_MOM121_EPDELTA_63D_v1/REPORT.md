# REGIME_INDEX_MOM_VOLFILTER_MOM121_EPDELTA_63D_v1

## 冻结规格
- 唯一变更：B 从 VWAP_MOM 换成 MOM12-1 Top10
- MOM12-1 = `Ref($close, 21) / Ref($close, 252) - 1`（协议 BASELINE_V1）
- A=EP_Qlib_Delta；Regime 仍为 mom63>0 且 vol63<vol252 → B，否则 A
- 调仓日复用原包 regime_decision_log；A 名单必须与原包一致
- CSI300 PIT；T Close / T+1 Open；Top10 EW；21 日；COST_V1；100k/200k
- Paper=NO；Live=NO
- Forward 未改: True
- 原 EPDELTA 包未改: True
- REGMOM25 包未改: True

## 交付 Gate
- status: PASS
- veto_reasons: []

## OOS 机械 S1–S18（不授权替换原策略）
- s_status: FAIL
- checks: {"S1": false, "S2": false, "S3": false, "S4": false, "S5": true, "S6": true, "S7": true, "S8": true, "S9": true, "S10": true, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true, "S17": true, "S18": true}
- 本包是替换 B 的试验，即使 S1–S18 全过也不授权替换原 EPDELTA，也不进入 Paper/Live

## HIST 窗声明
- W_2007_2016 / W_2006_2026 的 PASS 只表示交付合规，不是 OOS 资格重判

## 结果
### W_2023_2026
- 100k: annual_net_excess=0.08441434364312661, sharpe=0.6026469530814896, mdd=-0.15749141187829985, switch_count=12, a_periods=34, b_periods=12, delta_vs_original=-0.1197719027049382
- 200k: annual_net_excess=0.09083945515264857, sharpe=0.5882688840207116, mdd=-0.18148818008366052, switch_count=12, a_periods=34, b_periods=12, delta_vs_original=-0.09702011598553151
- A mismatch count=0; B-day name diff vs original=12
- B_period_return=-0.08908222188436044, B_period_excess=-0.10105703264113719
- 只读对照 REGMOM25 100k annual_net_excess=0.17215590350632537, delta=-0.08774155986319876

### W_2007_2016
- 100k: annual_net_excess=-0.08168973414862601, sharpe=0.06451898167752096, mdd=-0.8506897427161584, switch_count=25, a_periods=83, b_periods=33, delta_vs_original=-0.025843530806575976
- 200k: annual_net_excess=-0.09016171959842412, sharpe=0.04421521515138293, mdd=-0.858701118804602, switch_count=25, a_periods=83, b_periods=33, delta_vs_original=-0.02415560017272733
- A mismatch count=0; B-day name diff vs original=33
- B_period_return=-0.4751786677063229, B_period_excess=-0.4677759695893622
- 只读对照 REGMOM25 100k annual_net_excess=-0.06199873836080594, delta=-0.019690995787820076

### W_2006_2026
- 100k: annual_net_excess=-0.032005191744677086, sharpe=0.27595821520100994, mdd=-0.8754038998490955, switch_count=59, a_periods=165, b_periods=76, delta_vs_original=0.010611002632019195
- 200k: annual_net_excess=-0.03509869681646083, sharpe=0.2661704783190956, mdd=-0.8807871841635982, switch_count=59, a_periods=165, b_periods=76, delta_vs_original=-0.0025108383528926748
- A mismatch count=0; B-day name diff vs original=76
- B_period_return=-0.03982191892146081, B_period_excess=-1.3813846304022286
- 只读对照 REGMOM25 100k annual_net_excess=-0.0006358648930093747, delta=-0.03136932685166771

