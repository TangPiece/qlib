【Cursor 执行授权申请】Market_Direction_Phase1A

申请对象：仅 Phase 1A 市场方向预测研究。
本次不申请 Phase 1D、1B、1C。
当前仍未执行：未训练、未拟合基线、未计算预测指标、未运行 Bootstrap。

协议准备状态：
- Phase 0 数据与标签：PASS / FROZEN
- TurningPoint Label v2：PASS / FROZEN
- Phase 1 总协议：PASS / FROZEN
- Phase 1A/1D Readiness：PASS
- Protocol Clarification：PASS
- Bootstrap Clarification：PASS
- ChatGPT 已确认协议准备阶段通过

当前授权：
- phase1a_execution_authorized = false
- phase1d_execution_authorized = false
- model_training_authorized = false
- baseline_fit_authorized = false
- prediction_metric_authorized = false
- bootstrap_run_authorized = false
- Paper=NO；Live=NO；Forward 未改

若授权 1A，拟严格执行的冻结范围：
- 宇宙：CSI300
- 标签：Phase 0 正式市场方向标签；FLAT 仅当 R=0
- 信号：T Close；标签收益 Close_{t+H}/Open_{t+1}-1
- H={1,5,10,21,42,63}；确认性主期限 H=21
- 切分：Train 2017-01-03~2020-12-31；Validation 2021-01-04~2022-12-30；OOS 2023-01-03~日历末日
- Purging：Train exit>=2021-01-04 剔除；Validation exit>=2023-01-03 剔除；Embargo=0
- 概率映射只允许 Train 拟合；K=3；p_c=(n_c+1)/(n+3)
- 当前冻结预测器仅为 B0/B1/B2；未冻结额外机器学习模型
- B0：Train 类别频率
- B1：Trend_21 符号条件概率；组内<30 回退 B0
- B2：冻结 MA Bull/Bear/Sideways；组内<30 回退 B0
- 主指标：自然对数 Log Loss、多分类 Brier、10 等宽箱最大类 ECE
- G1/G2：点估计改善，且 LogLoss 与 Brier 配对差值 95% CI 上界均 < 0
- G3：年度比较使用固定 Train-B0
- Bootstrap：circular block，L(H)=H，确认性 L=21，B=1000，seed=21
- 执行时额外保存：RNG 算法及版本、每次区块起始索引、实际抽样日期、有效样本数、配对抽样标识
- OOS 只作一次性历史证据
- 不改标签、特征、基线、门槛
- 不因 Validation 不理想改协议
- 失败不得靠调阈值改判 PASS
- 1A 结果不作为 1D 前置条件

约束事实：不改 Forward；不开 Paper/Live；勿重跑已完成审计。
