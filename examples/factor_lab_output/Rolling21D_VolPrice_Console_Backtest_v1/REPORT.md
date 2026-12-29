# REPORT — Rolling21D_VolPrice_Console_Backtest_v1

性质：用户授权的展示用回测，结果写入控制台「历史训练结果」。非研究结论，非 Portfolio 阶段裁决；Paper = NO，Live = NO。

## 规格

- 信号：Alpha 阶段冻结 recorder 的 OOS pred.pkl（只读），11 个模型（A_Ridge、A_LightGBM seed 0–4、B_LSTM seed 0–4）
- 调仓：OOS 首个信号日（2023-01-03）起每第 21 个交易日取一次截面（共 45 次），次日开盘成交；其余日期无信号、持仓不动
- 策略：`TopkEqualWeightRebalanceStrategy`（Qlib `WeightStrategyBase` 子类），Top 10 等权，risk_degree 0.95
- 引擎：Qlib `PortAnaRecord` + SimulatorExecutor；deal_price = open，涨跌停 9.5%，买 0.05% / 卖 0.15%，最低 5 元，100 股整手，基准 SH000300
- 区间：2023-01-03 至 2026-11-19；资金 10 万 / 20 万各一条，共 22 条
- 回测 mlruns 独立存放于本包；Alpha 冻结 recorder 未写入

不用 `TopkDropoutStrategy(n_drop=topk)` 的原因：本仓库 `plan_topk_dropout` 的 bottom 卖出会从合并候选底部向上连续卖满
n_drop 只持仓（上游 Qlib 只卖排在合并候选末 n_drop 名中的持仓），n_drop = topk 时会清空全部持仓。

## 结果（含成本超额年化 / 信息比率 / 超额最大回撤；期末资产）

见 `CONSOLE_BACKTEST_RESULTS.json`；日志 `run.log`（首次尝试缺 label.pkl 依赖被 PortAnaRecord 跳过，见 `run_attempt1_failed.log`，已清除重跑）。

## 核验

- 22 个 `*_positions.json` + 22 个 `*_train_profile.json` 写入 console/data/runs，控制台 `_list_results` 识别 22 条，类型「训练模型」
- 实际成交日 45–46 天，均为调仓信号次日；10 万账户因整手约束中位持仓 9 只
- Alpha 冻结清单 --verify ok；FROZEN_RUN_RESULTS.json sha256 b286ee97… 未变；EP Forward 90 文件校验通过
