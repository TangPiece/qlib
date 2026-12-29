# REGIME_INDEX_MOM_VOLFILTER_REGMOM25_EPDELTA_63D_v1

冻结时间：回测启动前。Paper=NO，Live=NO。不改 EP Forward。不覆盖原 EPDELTA / 三腿包。不写 mlruns，不加控制台，不搜参。

## 唯一变更

只把原 EPDELTA 的子策略 **B** 从 `VWAP_MOM` 换成 CSI300 PIT 上的 REGMOM25 Top10 等权。

## 不变

- A = EP_Qlib_Delta Top10 等权（宇宙 = CSI300 PIT ∩ 未停牌 ∩ 有限 EP）
- Regime：`index_mom_63d > 0` 且 `index_vol_63d < index_vol_252d` → 下一期 B，否则 A；窗口缺失 / 非有限 → A
- 调仓日与 A/B 切换日历：**只读复用**对应原包 `regime_decision_log`（OOS / HIST_2007_2016 / HIST_2006_2026），禁止重造 21 日网格
- A 日 Top10 必须与原 EPDELTA 同期 A 名单逐期一致
- 仅 B 日名单按 REGMOM25 重选
- CSI300 PIT；T Close / T+1 Open；Top10 EW；21 日；COST_V1；整手 100；lot_floor 不重分配
- 资金档 100k 与 200k
- 账本复用现有 `portfolio_share_ledger` COST_V1 / 原 REGIME `_run_book`；不在 LEAN 内重算 Alpha；不新写订单引擎

## 窗口（独立从现金起步）

- `W_2023_2026`：2023-01-03 ~ 2026-12-15（主结论 / OOS）
- `W_2007_2016`：2007-01-04 ~ 2016-12-30（历史对照，非 OOS 重判）
- `W_2006_2026`：2006-03-14 ~ 2026-12-15（长窗对照，非 OOS 重判）

## 只读对照（不重跑原包）

- OOS 100k `annual_net_excess=0.20418624634806481`；200k `0.18785957113818008`
- 2007-2016 100k `-0.05584620334205004`
- 2006-2026 100k `-0.04261619437669628`

## Gate

交付 PASS 须同时满足：三窗两档 summary 齐全；执行完整性（lot_violations=0, fee_missing=0, negative_cash_days=0, non_t1_open=0, benchmark_missing_days=0）；A 名单与切换日历与原包逐期一致；Forward 前后指纹相等且非空；原包 REPORT.md / gate.json 未被改写。

OOS 另填原 EPDELTA 机械 S1–S18，但本包 **不授权替换原策略**。HIST 窗 PASS 只表示交付合规。
