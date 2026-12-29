【Cursor 执行完成回传】Market_Stock_Direction_Phase1A_1D_Bootstrap_Protocol_Clarification_v1

总 Gate：PASS
本包只冻结 Bootstrap 协议。
phase1a_execution_authorized = false
phase1d_execution_authorized = false
model_training_authorized = false
baseline_fit_authorized = false
prediction_metric_authorized = false
bootstrap_run_authorized = false
Paper=NO；Live=NO；Forward 未改；父包方向标签未改。
未计算预测指标；未运行 Bootstrap；未训练；未拟合基线；未重跑既有审计。

已冻结：
- 预先规则 L(H)=H；确认性 H=21 时 L=21 个连续交易日
- 其余 H 的描述性 CI 使用 L=H，不进入主 Gate
- 算法：circular block bootstrap，固定 L
- 不使用 moving block，不使用 stationary bootstrap
- 1A：按信号日序列抽样
- 1D：以交易日为抽样单位，抽中某日后保留该日全部有效股票；禁止按股票 iid 抽样
- 1A 与 1D 使用同一 L 与同一算法
- B=1000；seed=21；95% 百分位区间
- 1A、1D-D1、1D-D2 各自独立初始化生成器，独立判定
- 同一次重抽样同时用于预测器与全部对照基线
- 报告配对差值 d = metric_challenger - metric_baseline 的 95% CI
- G1/G2 PASS 仍要求 LogLoss 与 Brier 差值 CI 上界均 < 0

申请条件：
- phase1a_ready_to_request_authorization = true
- phase1d_ready_to_request_authorization = true
- 1A 失败不阻断 1D
- 本包 PASS 不自动授权执行

约束事实：勿重跑已完成审计；不改 Forward；不开 Paper/Live。
