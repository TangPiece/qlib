# REGIME_INDEX_MOM_VOLFILTER_REGMOM25_EPDELTA_63D_v1

## 冻结规格
- 唯一变更：B 从 VWAP_MOM 换成 REGMOM25 Top10
- A=EP_Qlib_Delta；Regime 仍为 mom63>0 且 vol63<vol252 → B，否则 A
- 调仓日复用原包 regime_decision_log；A 名单必须与原包一致
- CSI300 PIT；T Close / T+1 Open；Top10 EW；21 日；COST_V1；100k/200k
- Paper=NO；Live=NO
- Forward 未改: True
- 原包未改: True

## 交付 Gate
- status: PASS
- veto_reasons: []

## OOS 机械 S1–S18（不授权替换原策略）
- s_status: PASS
- checks: {"S1": true, "S2": true, "S3": true, "S4": true, "S5": true, "S6": true, "S7": true, "S8": true, "S9": true, "S10": true, "S11": true, "S12": true, "S13": true, "S14": true, "S15": true, "S16": true, "S17": true, "S18": true}
- 本包是替换 B 的试验，即使 S1–S18 全过也不授权替换原 EPDELTA，也不进入 Paper/Live

## HIST 窗声明
- W_2007_2016 / W_2006_2026 的 PASS 只表示交付合规，不是 OOS 资格重判

## 结果
### W_2023_2026
- 100k: annual_net_excess=0.17215590350632537, sharpe=0.8629641278565359, mdd=-0.20277569249756466, switch_count=12, a_periods=34, b_periods=12, delta_vs_original=-0.032030342841739445
- 200k: annual_net_excess=0.20470205363905292, sharpe=0.9226965548243287, mdd=-0.21813749519342318, switch_count=12, a_periods=34, b_periods=12, delta_vs_original=0.016842482500872835

### W_2007_2016
- 100k: annual_net_excess=-0.06199873836080594, sharpe=0.13744479127427717, mdd=-0.8308417891196856, switch_count=25, a_periods=83, b_periods=33, delta_vs_original=-0.0061525350187559
- 200k: annual_net_excess=-0.07095465528717393, sharpe=0.11660924744321555, mdd=-0.839930708362298, switch_count=25, a_periods=83, b_periods=33, delta_vs_original=-0.0049485358614771435

### W_2006_2026
- 100k: annual_net_excess=-0.0006358648930093747, sharpe=0.3764980652489107, mdd=-0.8083656825680938, switch_count=59, a_periods=165, b_periods=76, delta_vs_original=0.04198032948368691
- 200k: annual_net_excess=0.000698629650112359, sharpe=0.37927501129224656, mdd=-0.8116517100727134, switch_count=59, a_periods=165, b_periods=76, delta_vs_original=0.03328648811368051

