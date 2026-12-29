# REPORT — Rolling5D_FeatureSet_Comparison_v1（周度）

性质：用户授权的探索性训练（"换成周度试试"），非预注册研究、非阶段闸门结论。
Paper = NO，Live = NO；EP Forward 校验通过（基准 `Rolling21D_FeatureSet_Comparison_v1/FORWARD_BASELINE_post_reboot.sha`）。

## 规格（相对 Rolling21D_FeatureSet_Comparison_v1 只改 3 处）

- 标签：`Ref($close,-5)/Ref($open,-1)-1`（次日开盘买入、持有到第 5 个交易日收盘）
- NW lag 与非重叠步长：5
- 回测调仓：每 5 个交易日（固定起点 0），Top10 等权、open 成交、交易成本与 21D 版相同
- 其余（Universe 与过滤、切分、处理器、特征集、超参数、seed 0–4、集成方式）不变；训练器为 21D 版的薄封装
- 对齐：25 个 recorder 的 pred 键集合、label 逐行一致，pred 无 NaN（包内自洽检查；周度无冻结参照）

## 结果（test 2023-01-03 ~ 2026-11-19，日度 Rank IC，5 seed 中位数）

| 组合 | Rank IC | NW t | ICIR | 2023 / 2024 / 2025 / 2026 | 集成 Rank IC |
|---|---|---|---|---|---|
| Alpha360 × LSTM | 0.0469 | 6.17 | 0.333 | 0.024 / 0.055 / 0.053 / 0.048 | 0.0494 |
| Alpha158 × LGB | 0.0437 | 5.51 | 0.304 | 0.022 / 0.069 / 0.032 / 0.057 | 0.0482 |
| L2 × LGB | 0.0333 | 5.59 | 0.283 | 0.020 / 0.035 / 0.028 / 0.054 | 0.0359 |
| Alpha360 × LGB | 0.0326 | 4.88 | 0.255 | 0.016 / 0.053 / 0.038 / 0.021 | 0.0343 |
| Alpha158+L2 × LGB | 0.0326 | 4.58 | 0.248 | 0.005 / 0.047 / 0.035 / 0.042 | 0.0359 |

## 集成信号展示回测（每 5 交易日调仓；超额年化 含成本 / 不含成本；含成本超额最大回撤）

| 组合 | 10 万 含成本 | 20 万 含成本 | 20 万 不含成本 | 20 万 超额 MDD |
|---|---|---|---|---|
| Alpha158 × LGB | 4.9% | 4.9% | 11.2% | −33.6% |
| Alpha360 × LGB | 4.7% | 4.4% | 10.4% | −35.9% |
| Alpha158+L2 × LGB | 3.9% | 1.8% | 7.0% | −34.2% |
| Alpha360 × LSTM | −2.4% | 0.2% | 7.0% | −37.2% |
| L2 × LGB | −0.7% | −2.0% | 3.7% | −40.5% |

10 条已写入控制台「历史训练结果」（`Rolling5D_*_ens5_{10w,20w}_top10_5d`）。

## 与 21D 版对照（事实）

- 周度 Rank IC 量级低于 21D（最佳 0.047 vs 0.073），但日度 IC 更稳定，NW t 全部 > 4.5（21D 为 1.9–4.3）。
- L2 在周度明显好于 21D（0.033 vs 0.022），与 Alpha360 × LGB 持平；叠加到 Alpha158 上仍未提升。
- 周度换仓的成本拖累约 5–7 个百分点/年（21D 约 1–2 个百分点），含成本后周度回测普遍不如 21D。

## 限制

同 21D 版：test 期已多次查看、按此表选择属于 OOS 选择；L2 原始日值入模、未中性化、未搜参；Top10 集中度高，
IC 排名与回测排名不一致（Alpha360 × LSTM 最明显）。

## 文件

`run_featureset_train_5d_v1.py`、`evaluate_and_backtest_5d_v1.py`、`FEATURESET_5D_RESULTS.json`、`RUN_LOG.jsonl`、
`train_lgb.log`、`train_lstm.log`、`evaluate.log`、`mlruns/`。
