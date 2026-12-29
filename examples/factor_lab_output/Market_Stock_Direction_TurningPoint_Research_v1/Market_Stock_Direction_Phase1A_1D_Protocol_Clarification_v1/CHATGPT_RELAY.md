【Cursor 执行完成回传】Market_Stock_Direction_Phase1A_1D_Protocol_Clarification_v1

总 Gate：PASS
本包只补齐协议定义并做只读核验。
phase1a_execution_authorized = false
phase1d_execution_authorized = false
phase1b_execution_authorized = false
phase1c_execution_authorized = false
model_training_authorized = false
baseline_fit_authorized = false
prediction_metric_authorized = false
Paper=NO；Live=NO；Forward 未改；父包方向标签未改。
未重跑准备包；未训练；未拟合 B0-B3；未计算预测指标。

完整率对账（H=21 个股）：
- 标签表行数 717992 = T 日有效收盘；T 日收盘缺失 7408 不在标签表
- 已标注 708884
- 准备包 98.7315% = 708884/717992，分母含右删失
- 缺失 9108 = 右删失 6300 + 到期价格缺失 2808
- Phase 0 99.6054% = 708884/711692，分母为到期且 T 日有效收盘
- 全部 PIT 口径 708884/725400 = 97.7232%
- 绝对与相对缺失集合相同；市场标签完整率 1
- Purging 先于缺失剔除；H=21 Train 评价样本 276728；Validation 评价样本 138911

已冻结评价定义：
- Log Loss 使用自然对数
- Brier 为多分类 sum_c (p_c-y_c)^2 的样本均值
- ECE 为主定义：最大类置信度、10 等宽箱；1A/1D 均 ECE<=0.10
- 概率下限 1e-15 后归一
- 市场 H=21 Train FLAT=0；平滑 FLAT 概率仅为加一先验
- G1/G2 PASS 要求点估计改善，且 LogLoss 与 Brier 差值 95% CI 上界 < 0
- CI：按信号日 block bootstrap，1000 次，种子 21
- 确认性检验只看 H=21；其余 H 只报告
- G3 各年使用同一套 Train-B0，不按年重估
- 1A 年样本<100 或 1D 年样本<10000 则 G3 不得 PASS
- Validation H=21：市场 2021=243 日、2022=221 日；个股 2021=72704、2022=66207

Purging 核验：
- 全部 H 泄漏 0；市场对齐失败 0
- 各期 purge 日数等于 H
- Train 最后保留退出日 2020-12-31 < 2021-01-04
- Validation 最后保留退出日 2022-12-30 < 2023-01-03
- 个股与市场可用日不一致天数 0；同日部分 purge 天数 0
- Embargo=0：跨期标签窗口已由 Purging 阻断

申请条件：
- phase1a_ready_to_request_authorization = true
- phase1d_ready_to_request_authorization = true
- 1A 与 1D 须分别独立申请；本包 PASS 不自动授权执行

约束事实：勿重跑已完成审计；不改 Forward；不开 Paper/Live；OOS 只作历史证据。
