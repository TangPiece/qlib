# FORWARD_OBSERVE_REGIME_INDEX_MOM_VOLFILTER_01

## 结论（当前）

- **status**: `WAITING`（不得写成 PASS / FAIL / READY）
- `forward_available_trading_days` = `0`
- `required_trading_days` = `63`
- 未满 63 新增交易日：**未计算** Forward Alpha / 组合 / 超额 / regime 指标（`metrics_computed=false`）
- Paper=NO；Live=NO
- EP Forward journal / meta：**未改**
- `FORWARD_OBSERVE_LOW_CLOSE_VWAP_DEV_01`：**未改动**
- `FORWARD_OBSERVE_LOW_RANGE_21D_01`：**未改动**

## 冻结规格摘要

| 项 | 定义 |
|---|---|
| 候选 | `REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_TOP10_EW` |
| F_A | `-1 * Mean(Abs($close / $vwap - 1), 21)` |
| F_B | `$vwap / Ref($vwap, 21) - 1` |
| Regime | mom63>0 且 vol63<vol252 → B，否则 A；不足 252 或缺字段 → A + `regime_window_missing` |
| Regime 窗口 | mom=63 / vol_short=63 / vol_long=252；mom 阈值=0.0（写死） |
| 宇宙 | CSI300 PIT（`instruments/csi300.txt`，`start<=T<=end`） |
| Forward 起始 | `2026-12-16` |
| 观察长度 | 新增 `63` 个交易日 |
| 当前 available | `0`（数据末端 `2026-12-15`） |
| 调仓 | 以 Forward 首个交易日为索引 0，取索引 0、21、42；信号 T Close，成交 T+1 Open；T+1 越窗则该调仓不成交；末仓持有至第 63 日收盘 |
| 组合 | Top10 EW；目标权重 10%；并列按代码字典序升序 |
| 资金 | ¥100,000 / ¥200,000 |
| 整手 | 100 股；`floor`；买不起一手 → `lot_floor`，现金保留，不重分配 |
| 费用 COST_V1 | 买/卖佣金 5bp、最低 ¥5；印花税仅卖侧：成交日早于 2023-08-28 为 1‰，否则 0.5‰；滑点 0 |
| 基准 | `sh000300` close |
| 前置引用 | OOS 包 `REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01` = PASS；Incremental 包 `INCREMENTAL_REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_OOS_01` = PASS（只读引用，本包不重跑） |

## COST_V1 成交规则（备查，写死）

- Signal：T Close；Entry：T+1 Open；`raw_open = $open / $factor`（factor 须有限且 >0）
- Top10 Equal Weight；21 交易日调仓；100k / 200k
- lot_floor：不足一手不买、不重分配
- 佣金：`max(成交额 * 0.0005, 5)`（买/卖）
- 印花税切点：2023-08-28（前 1‰ / 后 0.5‰，仅卖）
- 滑点：0
- Regime 决策：信号日 T 收盘后判定；下一期执行所选因子；禁止未来函数
- 本包只做 Forward **观察规格冻结**；不做 Paper / Live / 真实下单

## Gate 标准 F0–F16（冻结备查；未满 63 不判 PASS/FAIL）

| Gate | 标准 |
|---|---|
| F0 | 新增交易日数 `=63` 才执行；少于 63 → `WAITING`，不计算指标 |
| F1 | Forward h=21 有效截面日数 `≥40` |
| F2 | Forward h=21 RankIC 均值 `>0` |
| F3 | Forward h=21 RankIC 的 Newey-West t `≥1.0` |
| F4 | Forward h=21 IC 均值 `>0` |
| F5 | 10 万档 Forward 累计净超额 `>0` |
| F6 | 20 万档 Forward 累计净超额 `>0` |
| F7 | 10 万档 Forward 年化 Sharpe `≥0.20` |
| F8 | 20 万档 Forward 年化 Sharpe `≥0.20` |
| F9 | 整手违规次数 `=0` |
| F10 | 费用漏计笔数 `=0` |
| F11 | 现金为负天数 `=0` |
| F12 | 非 T+1 Open 成交次数 `=0` |
| F13 | 目标不可交易次数 / 目标总次数 `≤0.05` |
| F14 | `sh000300` 在 Forward 全部交易日 close 缺失日数 `=0` |
| F15 | Forward 有效调仓日数 `≥2` |
| F16 | `regime_decision_log` 完整（含 mom/vol63/vol252/selected/missing；无无原因 null） |

覆盖率、公告日 `UNVERIFIED`、账户/超额最大回撤：只报告，不触发停止。

## Gate 结果（当前）

- status: **WAITING**
- veto_triggered: false
- veto_reasons: []
- checks: 未评（F0 未满足；禁止对 F1–F16 填 PASS/FAIL）
- metrics_computed: false

## 与已 PASS 包的引用关系

- OOS：`REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01` → status PASS（只读；本包不重跑 Alpha/Portfolio/Regime）
- Incremental：`INCREMENTAL_REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_OOS_01` → status PASS（只读；本包不重跑）
- 本包：仅 Forward 观察 WAITING；满 63 新增交易日后再机械计算并回传数字

## 本包明确不做

- 不计算满窗 Forward 指标；不伪造数字
- 不重跑历史 Alpha / Portfolio / Incremental / OOS
- 不进 Paper / Live；不改 EP Forward journal / meta
- 不改动 `FORWARD_OBSERVE_LOW_CLOSE_VWAP_DEV_01` 与 `FORWARD_OBSERVE_LOW_RANGE_21D_01`
- 不搜参；不改窗口 / TopK / 资金 / 费用 / H / Regime 阈值
- 不跑 LEAN；不开下一搜索包；不 AI Relay

## 产物清单

- `forward_status.json`
- `gate_forward_regime_index_mom_volfilter.json`
- `run_meta.json`
- `REPORT.md`
- 空壳（`computed: false` / `reason: WAITING` / `metrics_computed: false`）：`forward_alpha.json`、`forward_portfolio_100k.json`、`forward_portfolio_200k.json`、`forward_excess.json`、`forward_execution_report.json`、`forward_coverage_report.json`、`forward_regime_report.json`

checked_at: `2026-12-17T10:49:08`
