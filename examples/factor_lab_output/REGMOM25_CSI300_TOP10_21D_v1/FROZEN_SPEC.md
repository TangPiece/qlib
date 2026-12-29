# REGMOM25_CSI300_TOP10_21D_v1

冻结时间：回测启动前。Paper=NO，Live=NO。不改 EP Forward。不覆盖原 EPDELTA / 三腿包。不写 mlruns，不加控制台，不搜参。不静默填补缺失。

## 策略

- 无 Regime、无 EP
- 每个 21 日信号日：CSI300 PIT 内 REGMOM25 高分 Top10 等权
- 因子公式见共享规格 `REGMOM25_SHARED_v1/FROZEN_SPEC.md`
- T Close 信号 / T+1 Open 成交；COST_V1；整手 100；lot_floor 不重分配
- 资金档 100k 与 200k 均报告
- 有效分数不足 10 → 硬失败

## 调仓网格

与对应窗口原 EPDELTA 信号日对齐，便于和独立 B 腿对照：

- OOS `W_2023_2026`：原包 `REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01` 的 signal_date
- `W_2007_2016`：原 HIST_2007 包 signal_date
- `W_2006_2026`：原 HIST_2006 包 signal_date
- IS `2017-01-03~2022-12-30`：无独立 EPDELTA 包；按协议从窗首日起每 21 个交易日一信号，且必须能 T+1 成交

## 阶段（FAIL 不自动升级）

1. Data：CSI300 PIT + `$adjclose` 覆盖；25 日窗口可计算。只记录覆盖率。
2. Alpha：Qlib 分数面板；Alphalens IC / Rank IC / 五分层。IS 与 OOS；主 horizon H=21；另报 H∈{10,21,42}
3. Incremental：相对 BASELINE_V1=MOM12-1（`Ref($close,21)/Ref($close,252)-1`）与原 VWAP_MOM（`$vwap/Ref($vwap,21)-1`）报告 Rank IC 与组合超额差。无冻结增量阈值则 `incremental_gate=UNVERIFIED`，不发明 PASS
4. Trading：同一 COST_V1 账本跑 IS、OOS、W_2007_2016、W_2006_2026；100k 与 200k

## Alpha / Trading 门

- Alpha：OOS IC>0 且 H∈{10,21,42} 至少两个同号（persistence 用 Rank IC 符号）
- Trading：OOS Top10 Net Excess>0 且 Sharpe>0；两档资金都报
- Alpha FAIL 时仍写交易数字，但总裁决不得写成可升级 / 不得把 Trading PASS 当作晋升

## gate.json 字段

`alpha_status`, `trading_status`, `pit_gate`, `persistence_gate`, `incremental_gate`, `trading_gate`, `capital_gate`, `verdict`
