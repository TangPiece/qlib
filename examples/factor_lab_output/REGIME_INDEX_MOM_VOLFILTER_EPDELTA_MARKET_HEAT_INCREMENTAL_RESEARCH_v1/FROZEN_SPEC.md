# REGIME_INDEX_MOM_VOLFILTER_EPDELTA_MARKET_HEAT_INCREMENTAL_RESEARCH_v1

状态：已冻结。先于回测落盘。Paper=NO。Live=NO。不改 EP Forward。不搜参。

## 问题

市场冷热能否为已冻结的 `REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D` 提供原 63 日动量+波动 Regime 之外的增量信息。

本包只做诊断。不替换原 Regime，不把冷/温/热映射成新的正式切换器，不改原冻结规格。

## 不变口径

- A = EP_Qlib_Delta，CSI300 PIT，Top10 等权
- B = `$vwap / Ref($vwap, 21) - 1`
- 原 Regime：`mom63>0 且 vol63<vol252` → 下一期 B，否则 A；窗口缺失 → A
- 信号 T Close；成交 T+1 Open；21 日调仓；COST_V1；整手 100；lot_floor 不重分配
- 资金 100,000 与 200,000 都报，不寻优
- 温度只用信号日收盘已知信息

## 市场冷热（沿用白马冻结公式，阈值不改）

沪深300 近 220 日收盘：

- `height = (mean(close[-5:]) - min) / (max - min)`
- `height < 0.20` → 冷
- `height > 0.90` → 热
- 否则若近 60 日 `max/min > 1.20` → 温
- 否则沿用上一期；首期默认温
- 220 日窗口不足：记 `warmup_fallback`，不得假装已判定

## 窗口

与已完成 EPDELTA 包对齐，各窗独立从现金起步：

- W_2023_2026：2023-01-03 ~ 2026-12-15（OOS，主结论窗）
- W_2007_2016：2007-01-04 ~ 2016-12-30（历史对照，非 OOS 重判）
- W_2006_2026：2006-03-14 ~ 2026-12-15（长窗对照，非 OOS 重判）

调仓日沿用对应原包 `regime_decision_log`，不改网格。

## 必须跑的账本

每个窗口、每档资金：

1. ORIG：原切换规则，用于复现对照
2. ALWAYS_A：每期都持 A
3. ALWAYS_B：每期都持 B

不跑「冷/温=A，热=B」替换账本。该映射已被预先排除，不得事后改成候选。

## 条件收益

每个调仓期：执行日（含）到下一执行日前一日；末期到窗末。

按信号日温度分组，报告：

- 期数、交易日数
- ALWAYS_A / ALWAYS_B 期间复合收益与相对沪深300超额
- `B−A` 期间收益差的均值、中位数
- 原 Regime 在该温度下选择 A/B 的次数

`n_periods < 8` 的格子标 `LOW_SAMPLE`，不得宣称条件优势。

## Gate

交付门（全部满足才 `DIAGNOSTIC_COMPLETE`）：

- D1 三窗 ORIG/ALWAYS_A/ALWAYS_B 的 100k/200k 报告生成
- D2 三窗 ORIG 100k `annual_net_excess` 与原包已发布数字绝对差 ≤ 1e-6
- D3 原包已选策略的 Top10 与本包对应 A/B 名单逐期一致
- D4 每个原调仓信号日都有温度；220 日窗口不足则 FAIL
- D5 Forward 未改
- D6 Paper=NO，Live=NO
- D7 未改原 EPDELTA 包，未搜温度阈值

增量门（只回答有没有增量，不授权切换）：

- 主窗 W_2023_2026：`mean(B−A | 热) > mean(B−A | 冷)` 且 `mean(B−A | 热) > 0`
- 对照窗 W_2007_2016：`mean(B−A | 热) > mean(B−A | 冷)`
- 上述任一格子 `LOW_SAMPLE` → `NOT_PROVEN`
- 否则条件不满足 → `FAIL`；满足 → `PASS`
- `does_not_authorize_strategy_switching = true`

总裁决：

- 交付门失败 → `FAIL`
- 交付完成 → `DIAGNOSTIC_COMPLETE`
- 增量门单独记录，不把 DIAGNOSTIC_COMPLETE 写成可切换

## 禁止

- 用 OOS 挑选温度映射或改阈值
- 静默填补缺失温度或缺失名单
- 把历史收益写成 Paper/Live 许可
- 覆盖已关闭的 EPDELTA / 白马包
