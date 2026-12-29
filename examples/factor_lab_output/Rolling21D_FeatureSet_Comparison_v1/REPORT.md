# REPORT — Rolling21D_FeatureSet_Comparison_v1

性质：用户授权的探索性训练（"用 Alpha158、Alpha360、L2 因子训练试试"），非预注册研究、非阶段闸门结论。
Paper = NO，Live = NO；EP Forward 未改；Rolling21D_VolPrice 冻结包未写入。

## 规格（除特征集外与冻结 Rolling21D_VolPrice_v1 完全相同）

- Universe csi300 PIT + 同一 21 日完整数据过滤；标签 `Ref($close,-21)/Ref($open,-1)-1`，CSRankNorm
- 切分 train 2017-01-03 ~ 2021-12-02 / valid 2022-01-04 ~ 2022-12-01 / test 2023-01-03 ~ 2026-11-19
- 特征处理 RobustZScoreNorm(clip)；LSTM 额外 Fillna（同 Qlib 官方 Alpha360 配置）
- 特征集：Alpha158（Qlib 原生 158 列）、Alpha360（Qlib 原生 360 列）、L2（仓库 100 个 L2 日频字段）、Alpha158+L2（258 列）
- 模型：LightGBM 超参数同冻结 A_LightGBM（Qlib Alpha158 基准），num_threads 4；LSTM 超参数同 Qlib Alpha360 基准；seed 0–4
- 全部预测通过冻结 protocol_eval.align_and_assert（280,736 行键、标签数值、939 天截面与冻结参照逐行一致）

## 结果（test 期日度 Rank IC，5 seed 中位数；NW t lag 20）

| 组合 | Rank IC | NW t | ICIR | 2023 / 2024 / 2025 / 2026 | 5-seed 集成 Rank IC |
|---|---|---|---|---|---|
| Alpha360 × LSTM | 0.0732 | 4.26 | 0.462 | 0.030 / 0.088 / 0.055 / 0.136 | 0.0815 |
| Alpha158 × LGB | 0.0567 | 2.67 | 0.326 | 0.021 / 0.082 / −0.004 / 0.138 | 0.0585 |
| Alpha360 × LGB | 0.0426 | 2.78 | 0.294 | 0.003 / 0.077 / 0.011 / 0.086 | 0.0450 |
| Alpha158+L2 × LGB | 0.0328 | 1.93 | 0.222 | 0.000 / 0.047 / 0.025 / 0.068 | 0.0359 |
| L2 × LGB | 0.0224 | 1.95 | 0.202 | −0.001 / 0.020 / 0.010 / 0.067 | 0.0259 |
| 冻结 B_LSTM（21×6 序列） | 0.0606 | 3.24 | 0.343 | 0.037 / 0.080 / 0.040 / 0.111 | — |
| 冻结 A_LightGBM（11 个自定义特征） | 0.0369 | 2.25 | 0.243 | −0.023 / 0.056 / 0.040 / 0.073 | — |

## 5-seed 集成信号的展示回测（Top10 等权、每 21 交易日调仓、open 成交、含成本；超额年化 / 超额最大回撤）

| 组合 | 10 万 | 20 万 |
|---|---|---|
| Alpha360 × LSTM | 5.6% / −19.5% | 6.1% / −19.0% |
| Alpha360 × LGB | 5.8% / −24.4% | 6.6% / −20.7% |
| Alpha158+L2 × LGB | 4.6% / −18.8% | 6.4% / −21.1% |
| Alpha158 × LGB | 2.4% / −43.2% | 0.6% / −43.8% |
| L2 × LGB | −8.0% / −53.8% | −7.1% / −49.5% |

10 条已写入控制台「历史训练结果」（`Rolling21D_*_ens5_{10w,20w}_top10_21d`）。

## 限制

- test 期 2023–2026 已在此前研究中被多次查看；按本表挑选最优特征集属于在 OOS 上做选择，结论需要新的预注册协议才能成立。
- L2 以原始日值入模（未做滚动平均、未做市值 / 行业中性化），未搜参；L2 的弱表现不等于 L2 信息无用。
- Rank IC（全截面）与 Top10 回测排名不一致（Alpha158 × LGB 最明显），Top10 集中度高、噪声大。
- 运行事故：23:40 前后 6 个进程并发加载 Alpha360 致内存耗尽、机器重启；中断 recorder 保留未删、只评价 FINISHED；
  LSTM seed 0–2 用 4 线程、seed 3–4 用 8 线程（线程数影响浮点归约顺序，不影响协议）。重启后 /tmp 中 Forward 基准丢失，
  Forward 90 个文件最近修改时间 2026-12-03（早于本次会话），据此重建基准 `FORWARD_BASELINE_post_reboot.sha`，结束后校验通过。

## 文件

`run_featureset_train_v1.py`（训练）、`evaluate_and_backtest_v1.py`（评价 + 回测 + 控制台导出）、`FEATURESET_RESULTS.json`、
`INTERIM_LGB_RESULTS.json`、`RUN_LOG.jsonl`、`train_*.log`、`evaluate.log`、`l2_coverage_v1.py` / `L2_COVERAGE.json`、`mlruns/`。
