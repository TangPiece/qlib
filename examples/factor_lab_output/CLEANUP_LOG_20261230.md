# 研究中间产物清理记录 2026-12-30

Paper=NO，Live=NO。EP Forward 未改动。

共删除 100 项，约 2.82 GB。`examples` 目录由 5.16 GB 降至 2.35 GB。

各研究包的报告、gate.json、汇总结果、净值、持仓和交易记录均保留。`data/`、控制台历史结果、仓库根目录 `mlruns` 以及冻结研究包未改动。

影响：`deepseek_diag_011.py`、`deepseek_diag_014.py`、`zhipu_regime_select_diag_v1.py` 以及三个 Rolling 训练包的评估脚本依赖已删除的中间产物，不能直接重跑。

## DeepSeek ETF 明细（22 项，1697.6 MB）

- `examples/factor_lab_output/DeepSeek_ETF_BB_RSI2_v1/universe.csv`：334.9 MB
- `examples/factor_lab_output/DeepSeek_ETF_BB_RSI2_v1/signals.csv`：24.1 MB
- `examples/factor_lab_output/DeepSeek_ETF_BROAD_TREND_LOWVOL_v1/universe.csv`：21.1 MB
- `examples/factor_lab_output/DeepSeek_ETF_BROAD_TREND_LOWVOL_v1/signals.csv`：3.7 MB
- `examples/factor_lab_output/DeepSeek_ETF_DC_ATR_v1/universe.csv`：334.9 MB
- `examples/factor_lab_output/DeepSeek_ETF_DC_ATR_v1/signals.csv`：19.2 MB
- `examples/factor_lab_output/DeepSeek_ETF_MACD_ADX_ATR_v1/universe.csv`：334.9 MB
- `examples/factor_lab_output/DeepSeek_ETF_MACD_ADX_ATR_v1/signals.csv`：38.3 MB
- `examples/factor_lab_output/DeepSeek_ETF_MA_Cross_v1/universe.csv`：334.9 MB
- `examples/factor_lab_output/DeepSeek_ETF_MA_Cross_v1/signals.csv`：20.9 MB
- `examples/factor_lab_output/DeepSeek_ETF_QUARTER_TREND_v1/universe.csv`：5.5 MB
- `examples/factor_lab_output/DeepSeek_ETF_QUARTER_TREND_v1/signals.csv`：6.9 MB
- `examples/factor_lab_output/DeepSeek_ETF_REGIME_TREND_v1/universe.csv`：70.5 MB
- `examples/factor_lab_output/DeepSeek_ETF_REGIME_TREND_v1/signals.csv`：6.9 MB
- `examples/factor_lab_output/DeepSeek_ETF_XS_MOM_RSI_v1/universe.csv`：16.5 MB
- `examples/factor_lab_output/DeepSeek_ETF_XS_MOM_RSI_v1/signals.csv`：14.4 MB
- `examples/factor_lab_output/DeepSeek_ETF_XS_RISKADJ_MOM_v1/universe.csv`：16.5 MB
- `examples/factor_lab_output/DeepSeek_ETF_XS_RISKADJ_MOM_v1/signals.csv`：21.6 MB
- `examples/factor_lab_output/DeepSeek_ETF_XS_TREND_LOWVOL_v1/universe.csv`：16.5 MB
- `examples/factor_lab_output/DeepSeek_ETF_XS_TREND_LOWVOL_v1/signals.csv`：19.4 MB
- `examples/factor_lab_output/DeepSeek_ETF_XS_TREND_VOLTARGET_v1/universe.csv`：16.5 MB
- `examples/factor_lab_output/DeepSeek_ETF_XS_TREND_VOLTARGET_v1/signals.csv`：19.4 MB

## 探索性训练记录（3 项，710.4 MB）

- `examples/factor_lab_output/Rolling5D_FeatureSet_Comparison_v1/mlruns`：280.5 MB
- `examples/factor_lab_output/Rolling21D_FeatureSet_Comparison_v1/mlruns`：275.7 MB
- `examples/factor_lab_output/Rolling21D_VolPrice_Console_Backtest_v1/mlruns`：154.3 MB

## 旧 workflow 实验（1 项，361.6 MB）

- `examples/mlruns/429827064989284208`：361.6 MB

## 下载缓存（1 项，109.1 MB）

- `examples/factor_lab_output/Strategy_Market_Data_Update_v1/cache`：109.1 MB

## 控制台孤立文件（24 项，0.1 MB）

- `examples/console/data/runs/ALSTM_Alpha158_20w_10n1_20261124_11:56_train_profile.json`：0.0 MB
- `examples/console/data/runs/ALSTM_Alpha158_20w_10n1_20261124_13:53_train_profile.json`：0.0 MB
- `examples/console/data/runs/ALSTM_Alpha158_20w_10n1_20261124_14:36_train_profile.json`：0.0 MB
- `examples/console/data/runs/ALSTM_Alpha158_20w_10n1_20261124_14:48_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_A_LightGBM_seed0_10w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_A_LightGBM_seed0_20w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_A_LightGBM_seed1_10w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_A_LightGBM_seed1_20w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_A_LightGBM_seed2_10w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_A_LightGBM_seed2_20w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_A_Ridge_10w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_A_Ridge_20w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_B_LSTM_seed0_10w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_B_LSTM_seed0_20w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_B_LSTM_seed2_10w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_B_LSTM_seed2_20w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_B_LSTM_seed3_10w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_B_LSTM_seed3_20w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_B_LSTM_seed4_10w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/Rolling21D_VolPrice_B_LSTM_seed4_20w_top10_21d_train_profile.json`：0.0 MB
- `examples/console/data/runs/LightGBM_Alpha158_rolling_7y1y_1m_20261029_live_book.json`：0.0 MB
- `examples/console/data/runs/LightGBM_Alpha158_rolling_7y1y_20261020_live_book.json`：0.0 MB
- `examples/console/data/runs/LightGBM_lightgbm_FactorLab165_2017_2026_20261123_live_book.json`：0.0 MB
- `examples/console/data/runs/rolling_lgb_7y1y_20261016_live_book.json`：0.0 MB

## 旧构建目录（1 项，4.1 MB）

- `build`：4.1 MB

## __pycache__（48 项，6.7 MB）

- `qlib/__pycache__`：0.1 MB
- `qlib/tests/__pycache__`：0.0 MB
- `qlib/utils/__pycache__`：0.2 MB
- `qlib/cli/__pycache__`：0.0 MB
- `qlib/contrib/__pycache__`：0.0 MB
- `qlib/contrib/eva/__pycache__`：0.0 MB
- `qlib/contrib/rolling/__pycache__`：0.0 MB
- `qlib/contrib/meta/__pycache__`：0.0 MB
- `qlib/contrib/meta/data_selection/__pycache__`：0.1 MB
- `qlib/contrib/model/__pycache__`：0.5 MB
- `qlib/contrib/report/__pycache__`：0.0 MB
- `qlib/contrib/report/analysis_position/__pycache__`：0.1 MB
- `qlib/contrib/data/__pycache__`：0.1 MB
- `qlib/contrib/data/l2_daily/__pycache__`：0.2 MB
- `qlib/contrib/data/l2_daily/groups/__pycache__`：0.1 MB
- `qlib/contrib/data/fund_cn/__pycache__`：0.2 MB
- `qlib/contrib/data/fund_cn/adapters/__pycache__`：0.1 MB
- `qlib/contrib/strategy/__pycache__`：0.1 MB
- `qlib/contrib/strategy/optimizer/__pycache__`：0.0 MB
- `qlib/backtest/__pycache__`：0.3 MB
- `qlib/workflow/__pycache__`：0.1 MB
- `qlib/workflow/task/__pycache__`：0.1 MB
- `qlib/workflow/online/__pycache__`：0.0 MB
- `qlib/model/__pycache__`：0.0 MB
- `qlib/model/ens/__pycache__`：0.0 MB
- `qlib/model/meta/__pycache__`：0.0 MB
- `qlib/model/interpret/__pycache__`：0.0 MB
- `qlib/data/__pycache__`：0.2 MB
- `qlib/data/dataset/__pycache__`：0.1 MB
- `qlib/data/storage/__pycache__`：0.1 MB
- `qlib/data/_libs/__pycache__`：0.0 MB
- `qlib/rl/__pycache__`：0.0 MB
- `qlib/strategy/__pycache__`：0.0 MB
- `tests/__pycache__`：0.4 MB
- `tests/backtest/__pycache__`：0.1 MB
- `examples/__pycache__`：2.5 MB
- `examples/factor_lab_output/Rolling5D_FeatureSet_Comparison_v1/__pycache__`：0.0 MB
- `examples/factor_lab_output/Rolling21D_VolPrice_Incremental_Value_v1/__pycache__`：0.0 MB
- `examples/factor_lab_output/Rolling21D_VolPrice_Console_Backtest_v1/__pycache__`：0.0 MB
- `examples/factor_lab_output/Rolling21D_FeatureSet_Comparison_v1/__pycache__`：0.0 MB
- `examples/factor_lab_output/Rolling21D_VolPrice_Incremental_Value_Method_Revision_v2/__pycache__`：0.0 MB
- `examples/benchmarks/ADARNN/__pycache__`：0.0 MB
- `examples/benchmarks/_rolling/__pycache__`：0.0 MB
- `examples/benchmarks/LightGBM/__pycache__`：0.2 MB
- `examples/index_399101_collector_v1/__pycache__`：0.2 MB
- `examples/index_399101_collector_v1/tests/__pycache__`：0.2 MB
- `examples/console/__pycache__`：0.2 MB
- `scripts/__pycache__`：0.0 MB

## 追加清理（15 项，180.0 MB）

- `examples/factor_lab_output/DeepSeek_CSI1000_LGBM_N20M20_v1/_cache`：19.5 MB
- `examples/factor_lab_output/DeepSeek_CSI1000_LGBM_N20M20_v2/_cache`：19.5 MB
- `examples/factor_lab_output/DeepSeek_CSI500_Holdout_2013_2016_v1/_cache`：7.7 MB
- `examples/factor_lab_output/DeepSeek_CAT_T0_v1/cat_t0_feature_panel_monthly.csv`：29.0 MB
- `examples/factor_lab_output/DeepSeek_CAT_T0_v1/cat_t0_universe_monthly_detail.csv`：9.8 MB
- `examples/factor_lab_output/DeepSeek_CAT_T0_v1/cat_t0_universe_monthly.csv`：6.3 MB
- `examples/factor_lab_output/DeepSeek_CAT_T0R_v1/cat_t0r_feature_panel_monthly.csv`：27.5 MB
- `examples/factor_lab_output/DeepSeek_CAT_T0R_v1/cat_t0r_universe_monthly.csv`：6.3 MB
- `examples/factor_lab_output/DeepSeek_Weekly_N20M5_v1/dev_r0/trades.csv`：11.1 MB
- `examples/factor_lab_output/DeepSeek_Weekly_N20M5_v1/dev_r1/trades.csv`：11.5 MB
- `examples/factor_lab_output/DeepSeek_Weekly_N20M5_v1/dev_r2/trades.csv`：11.3 MB
- `examples/factor_lab_output/DeepSeek_A158_A360_L2_Weekly_v1/dev_r0/trades.csv`：8.4 MB
- `examples/factor_lab_output/DeepSeek_A158_A360_L2_Weekly_v1/dev_r1/trades.csv`：5.9 MB
- `examples/factor_lab_output/DeepSeek_A158_A360_L2_Weekly_v1/dev_r2/trades.csv`：6.0 MB
- `temp/temp.py`：0.0 MB
