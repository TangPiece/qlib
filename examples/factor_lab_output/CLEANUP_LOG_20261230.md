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

## 第三轮：清理 examples 顶层研究脚本

删除 171 个未通过或未在使用的 `examples/*.py` 研究脚本（约 5.3 MB），保留 43 个。被删脚本均可从 git 提交 `3666b12b` 恢复。`factor_lab_output/`、`console/`、`benchmarks/` 等子目录未改动。

### 验证结果

- 43 个保留脚本逐个独立导入成功。
- 在临时目录副本上运行 13 个非训练策略预测（覆盖 10 类可预测策略及 HIST、IS 窗口），全部成功。
- 与已有预测文件对比：10 个内容一致；`EP_Qlib_Topk_IS_100k` 仅多出旧文件没有的 `arm` 字段；2 个 HIST 窗口此前没有预测文件。
- 对 7 个当时处于非调仓日的策略，在内存中强制走调仓分支，均选出 10 只目标股票。
- 重启控制台后，`/api/results`（70 条）和 `/api/strategy_brief` 与删除前完全一致。
- 70 个 `*_positions.json` 及 `console/data/runs` 其余文件哈希不变。
- Paper=NO，Live=NO，EP Forward 文件哈希不变。

### 保留脚本（43）

- `alpha_low_vol_21d_oos_01.py`
- `console_nontrain_ic.py`
- `console_nontrain_ic_backfill_01.py`
- `console_strategy_brief.py`
- `console_strategy_identity.py`
- `deepseek_cta_etf_trend_v1.py`
- `deepseek_cta_etf_trend_v2_lowvol.py`
- `export_cta_etf_trend_console_positions.py`
- `export_last_run_graphs.py`
- `export_low_close_vwap_dev_console_positions.py`
- `export_low_range_console_positions.py`
- `export_low_upper_shadow_console_positions.py`
- `export_low_vol_console_positions.py`
- `export_regime_epdelta_console_positions.py`
- `export_regime_epdelta_hist_2006_2026_console_positions.py`
- `export_regime_index_mom_volfilter_console_positions.py`
- `export_regime_index_mom_volfilter_hist_2006_2026_console_positions.py`
- `export_triple_sleeve_2006_2026_diagnostic_console_positions.py`
- `export_triple_sleeve_diagnostic_console_positions.py`
- `low_close_vwap_dev_21d_csi300_oos_01.py`
- `low_range_21d_csi300_oos_01.py`
- `low_upper_shadow_21d_csi300_oos_01.py`
- `pit_turnover_audit_01.py`
- `portfolio_low_vol_21d_oos_01.py`
- `predict_nontrain_live_signal.py`
- `qlib_model_trading_qualification_v1.py`
- `quant_model_research_v2_p1_train.py`
- `regime_index_mom_volfilter_hist_2007_2016_01.py`
- `regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_hist_2006_2026_01.py`
- `regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01.py`
- `regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_hist_2006_2026_01.py`
- `regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_hist_2007_2016_01.py`
- `regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_oos_01.py`
- `run_all_model.py`
- `test_verify_anomaly_leak.py`
- `triple_sleeve_2006_2026_diagnostic_v1.py`
- `triple_sleeve_list_holdings_named_v1.py`
- `triple_sleeve_sc_current_snapshot_diagnostic_v1.py`
- `triple_sleeve_wh_etf_sc_hist_v1.py`
- `update_strategy_market_data_v1.py`
- `verify_anomaly.py`
- `verify_frozen_run.py`
- `workflow_by_code.py`

### 删除脚本（171）

- `ab_switch_e_yearly_readonly_v1.py`
- `ab_switch_validation_hist_2006_2022_frozen_v1.py`
- `combo50_regime_and_closevwapdev_21d_csi300_oos_01.py`
- `combo_close_vwap_dev_intraday_vol_21d_csi300_oos_01.py`
- `combo_zs_closevwapdev_vwapmom_21d_csi300_oos_01.py`
- `core7030_regime_lowclosevwap_21d_csi300_2017_2026_01.py`
- `csi300_etf_c2_ma5_ma60_d0_v1.py`
- `csi300_etf_c2_ma5_ma60_hist_2017_2026_frozen_v1.py`
- `csi300_etf_ma_divergence_sell_2017_2026_frozen_v1.py`
- `csi300_etf_ma_divergence_sell_d0_v1.py`
- `csi300_etf_ma_filter_exploration_2017_2026_frozen_v1.py`
- `csi300_etf_ma_filter_exploration_d0_v1.py`
- `csi300_etf_ma_mech04_2015_2026_frozen_v1.py`
- `csi300_etf_ma_mech04_d0_v1.py`
- `csi300_etf_single_asset_trend_d0_v1.py`
- `csi300_etf_single_asset_trend_d0_v2.py`
- `csi300_etf_single_asset_trend_hist_2017_2026_frozen_v2.py`
- `csi300_etf_vnms_mech01_hist_100k_v1.py`
- `csi300_etf_vnms_mech01_signals_v1.py`
- `csi300_etf_vnms_mech01_static_audit_v1.py`
- `deepseek_a158_a360_l2_weekly_v1.py`
- `deepseek_cat_t0_v1.py`
- `deepseek_cat_t0r_v1.py`
- `deepseek_cat_t1_v1.py`
- `deepseek_cat_t2_v1.py`
- `deepseek_csi1000_lgbm_n20m20_v1.py`
- `deepseek_csi1000_lgbm_n20m20_v2.py`
- `deepseek_csi1000_lgbm_n20m20_v3.py`
- `deepseek_csi500_holdout_2013_2016_v1.py`
- `deepseek_csi800_rev5_turn_weekly_v1.py`
- `deepseek_cta_etf_trend_v1_archive.py`
- `deepseek_cta_etf_trend_v1_diag.py`
- `deepseek_diag_011.py`
- `deepseek_diag_013.py`
- `deepseek_diag_014.py`
- `deepseek_etf_bb_rsi2_v1.py`
- `deepseek_etf_broad_trend_lowvol_v1.py`
- `deepseek_etf_dc_atr_v1.py`
- `deepseek_etf_ma_cross_v1.py`
- `deepseek_etf_macd_adx_atr_v1.py`
- `deepseek_etf_quarter_trend_v1.py`
- `deepseek_etf_regime_trend_v1.py`
- `deepseek_etf_xs_mom_rsi_v1.py`
- `deepseek_etf_xs_riskadj_mom_v1.py`
- `deepseek_etf_xs_trend_lowvol_v1.py`
- `deepseek_etf_xs_trend_voltarget_v1.py`
- `deepseek_fixed10_etf_cash_2017_2026_01.py`
- `deepseek_fixed10_etf_cash_d1_d2.py`
- `deepseek_fixed10_etf_cash_e_delivery.py`
- `deepseek_fixed10_etf_cash_f_delivery.py`
- `deepseek_fixed10_etf_cash_g_close.py`
- `deepseek_weekly_n20m5_v1.py`
- `diag_2025_panel_close_vwap_dev_01.py`
- `direction_label_and_data_qualification_v1.py`
- `direction_label_phase0_remediation_v1.py`
- `direction_turning_point_label_regeneration_v1.py`
- `etf_availability_audit_2017_2026_01.py`
- `etf_mom126_stock20_csi300_2017_2026_01.py`
- `etf_stock_trend200_504010_csi300_2017_2026_01.py`
- `etf_stock_trend200_5050_csi300_2017_2026_01.py`
- `incremental_low_range_21d_oos_01.py`
- `incremental_low_vol_21d_oos_01.py`
- `incremental_regime_index_mom_volfilter_vwapmom_closevwapdev_oos_01.py`
- `lightgbm_model_research_v1_final_archive.py`
- `lightgbm_model_research_v1_oos_qualification.py`
- `lightgbm_model_research_v1_p0.py`
- `lightgbm_model_research_v1_p0_final_dividend.py`
- `lightgbm_model_research_v1_p0_remediation.py`
- `lightgbm_model_research_v1_p1.py`
- `lightgbm_model_research_v1_p1_directed_audit.py`
- `low_amihud_21d_csi300_oos_01.py`
- `low_amount_cv_21d_csi300_oos_01.py`
- `low_amount_growth_21d_csi300_oos_01.py`
- `low_change_abs_21d_csi300_oos_01.py`
- `low_close_pos_21d_csi300_oos_01.py`
- `low_downside_vol_21d_csi300_oos_01.py`
- `low_hl_spread_vol_21d_csi300_oos_01.py`
- `low_intraday_vol_21d_csi300_oos_01.py`
- `low_lower_shadow_21d_csi300_oos_01.py`
- `low_open_abs_ret_21d_csi300_oos_01.py`
- `low_open_vwap_dev_21d_csi300_oos_01.py`
- `low_overnight_downside_vol_21d_csi300_oos_01.py`
- `low_overnight_gap_21d_csi300_oos_01.py`
- `low_overnight_ret_mean_21d_csi300_oos_01.py`
- `low_overnight_ret_vol_21d_csi300_oos_01.py`
- `low_parkinson_vol_21d_csi300_oos_01.py`
- `low_volume_growth_21d_csi300_oos_01.py`
- `low_volume_price_corr_21d_csi300_oos_01.py`
- `low_vwap_prem_21d_csi300_oos_01.py`
- `low_vwap_vol_21d_csi300_oos_01.py`
- `market_direction_phase1a_execution_v1.py`
- `market_direction_turn_t1_v1.py`
- `market_direction_turn_t2_v1.py`
- `mom63_stock_510300_511010_csi300_2017_2026_01.py`
- `phase1a_1d_bootstrap_protocol_clarification_v1.py`
- `phase1a_1d_execution_readiness_v1.py`
- `phase1a_1d_protocol_clarification_v1.py`
- `phase1d_pairwise_completeness_audit_v1.py`
- `pit_amount_audit_01.py`
- `quant_model_research_v2_p0.py`
- `quant_model_research_v2_p1_doc_audit.py`
- `quant_model_research_v2_p1_freeze.py`
- `quant_model_research_v2_p1_freeze_final.py`
- `quant_model_research_v2_p1_protocol_closure.py`
- `quant_model_research_v2_p1_quality_audit.py`
- `regime_index_mom_volfilter_comprehensive_review_v1.py`
- `regime_index_mom_volfilter_epdelta_market_heat_incremental_research_v1.py`
- `regime_index_mom_volfilter_mom121_epdelta_63d.py`
- `regime_index_mom_volfilter_regmom25_epdelta_63d.py`
- `regime_index_mom_volfilter_score_scale_diag_t9d_v1.py`
- `regime_index_mom_volfilter_score_switch_hist_2007_2016_v1.py`
- `regime_index_mom_volfilter_score_switch_t8_v1.py`
- `regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_repro_01.py`
- `regime_index_mom_volfilter_vwapmom_epdelta_63d_close_fill.py`
- `regime_index_mom_volfilter_vwapmom_epdelta_63d_dma_sma20_60.py`
- `regime_index_mom_volfilter_vwapmom_epdelta_63d_ma50_200_close.py`
- `regime_index_mom_vwapmom_closevwapdev_63d_csi300_oos_01.py`
- `regmom25.py`
- `regmom25_csi300_top10_21d_v1.py`
- `rev_21d_csi300_oos_01.py`
- `stock_cash_mom126_vol21_mom126_range_csi300_2017_2026_02.py`
- `stock_cash_mom126_vol21_range42_csi300_2017_2026_01.py`
- `stock_cs_direction_score_topk_v1.py`
- `stock_cs_direction_t3_v1.py`
- `stock_cs_direction_t4_v1.py`
- `stock_cs_direction_t5_v1.py`
- `stock_cs_direction_t6_v1.py`
- `stock_cs_direction_t7_v1.py`
- `stock_direction_phase1d_execution_v1.py`
- `stock_only_regime3_mom_defensive_cash_21d_csi300_2017_2026_01.py`
- `switch_close_vwap_dev_range_63d_csi300_oos_01.py`
- `switch_track_63d_closevwapdev_vwapmom_csi300_oos_01.py`
- `triple_sleeve_2006_2026_return_attribution_audit_v1.py`
- `triple_sleeve_sc_399101_discrepancy_investigation_v1.py`
- `triple_sleeve_sc_399101_rule_reconstruction_research_v1.py`
- `triple_sleeve_sc_pit_data_qualification_v1.py`
- `zhipu_a52_csi800_v1.py`
- `zhipu_abtv_csi800_v1.py`
- `zhipu_ag_csi800_v1.py`
- `zhipu_alv_csiall_v1.py`
- `zhipu_anch_csi800_v1.py`
- `zhipu_bsr_csi800_v1.py`
- `zhipu_cfy_csi800_v1.py`
- `zhipu_csp_csi800_v1.py`
- `zhipu_dnb_csi800_v1.py`
- `zhipu_ecq_csi800_v1.py`
- `zhipu_fm_csi800_v1.py`
- `zhipu_garp_csi500_v1.py`
- `zhipu_grow_csi800_v1.py`
- `zhipu_illiq_csi800_v1.py`
- `zhipu_ivol_csi800_v1.py`
- `zhipu_lq_csi300_v1.py`
- `zhipu_ltr_csi800_v1.py`
- `zhipu_mom_illiq_csi1000_v1.py`
- `zhipu_onrv_csi800_v1.py`
- `zhipu_ovid_csi800_v1.py`
- `zhipu_path_csi800_v1.py`
- `zhipu_ql_csi800_v1.py`
- `zhipu_regime_select_diag_v1.py`
- `zhipu_regime_select_task2_v1.py`
- `zhipu_rmom_csi800_v1.py`
- `zhipu_s005_cost_stress_v1.py`
- `zhipu_s005_stability_diag_v1.py`
- `zhipu_seas_csi800_v1.py`
- `zhipu_skew_csi800_v1.py`
- `zhipu_smr_csi800_v1.py`
- `zhipu_sr_idx_v1.py`
- `zhipu_uva_csi800_v1.py`
- `zhipu_value_csi800_v1.py`
- `zhipu_vwpd_csi800_v1.py`
- `zhipu_wick_csi800_v1.py`
