# REGMOM25_CSI300_TOP10_21D_v1

## 冻结规格
- 独立 REGMOM25 Top10 EW；无 Regime、无 EP
- CSI300 PIT；$adjclose；T Close / T+1 Open；21 日；COST_V1；100k/200k
- OOS/HIST 网格对齐原 EPDELTA 信号日；IS 从 2017-01-03 起每 21 日
- Paper=NO；Live=NO
- Forward 未改: True
- 原包未改: True

## Gate
- data_status: PASS
- alpha_status: FAIL
- pit_gate: PASS
- persistence_gate: FAIL
- incremental_gate: UNVERIFIED
- trading_gate: FAIL
- capital_gate: PASS
- trading_status: FAIL
- verdict: NOT_UPGRADEABLE_ALPHA_FAIL
- blockers: []

## Alpha
- persistence: {"oos_rank_ic_h21": -0.004301274259016974, "oos_pearson_ic_h21": 0.0019864644150455303, "signs_h10_h21_h42": [-1, -1, -1]}

## Incremental（只报告）
- rank_ic_regmom25_oos_h21: -0.004301
- rank_ic_mom12_1_oos_h21: 0.027410
- rank_ic_vwap_mom_oos_h21: -0.004309
- delta_rank_ic_vs_mom12_1: -0.031712
- delta_rank_ic_vs_vwap_mom: 0.000008
- residual_vs_mom12_1: {"n": 923, "mean": -0.0010132778673566827, "icir": -0.005491745140191406, "hit_rate": 0.5341278439869989}

## Trading
### W_IS
- 100k: annual_net_excess=-0.12106798035314503, sharpe=-0.2888385115382963, mdd=-0.4886884423366622
- 200k: annual_net_excess=-0.12812410979826672, sharpe=-0.2497791369450417, mdd=-0.5662240343639257

### W_2023_2026
- 100k: annual_net_excess=-0.14242319986045693, sharpe=-0.6011662817992328, mdd=-0.5374809007252809
- 200k: annual_net_excess=-0.10351975279098546, sharpe=-0.23835884038546093, mdd=-0.46546524385285815

### W_2007_2016
- 100k: annual_net_excess=-0.14715640698945043, sharpe=-0.1447287851006662, mdd=-0.8940331788706547
- 200k: annual_net_excess=-0.1721414995022038, sharpe=-0.19967698829805267, mdd=-0.9217912181828187

### W_2006_2026
- 100k: annual_net_excess=-0.1491612423237726, sharpe=-0.1535499506005911, mdd=-0.9698782726231557
- 200k: annual_net_excess=-0.1665802687469513, sharpe=-0.19450218731849864, mdd=-0.9804974914747947

## 晋升声明
- Alpha FAIL：交易数字已落盘，总裁决不可升级，不得把 Trading 结果当作晋升依据。
