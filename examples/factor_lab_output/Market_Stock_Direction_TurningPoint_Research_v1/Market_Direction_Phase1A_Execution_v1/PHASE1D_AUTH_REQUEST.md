【Cursor 执行授权申请】Stock_Direction_Phase1D

申请对象：仅 Phase 1D。D1 个股绝对方向与 D2 个股相对方向分别判定。
本次不申请 1A 重跑、1B、1C。
1A 结果不作为 1D 前置通过条件。
当前仍未执行 1D：未拟合 1D 基线、未计算 1D 预测指标、未运行 1D Bootstrap。

Phase 1A 冻结状态：
- 总体 CONDITIONAL
- G1 预测能力未成立
- G2 FAIL，解释为 NO_DEMONSTRATED_INCREMENTAL_VALUE
- G3_LINE=PASS_WITH_MODEL_DIFFERENCES
- OOS 未执行
- 交易资格 NOT_QUALIFIED
- 额外模型训练 NOT_AUTHORIZED

当前授权：
- phase1d_execution_authorized = false
- model_training_authorized = false
- Paper=NO；Live=NO；Forward 未改

若授权 1D，拟严格执行的冻结范围：
- 宇宙：信号日 CSI300 PIT
- D1 标签：STOCK_UP / STOCK_DOWN / STOCK_FLAT
- D2 标签：RELATIVE_UP / RELATIVE_DOWN / RELATIVE_FLAT
- D1 与 D2 不得合并评价
- H={1,5,10,21,42,63}；确认性主期限 H=21
- 切分、Purging、Embargo=0 与已冻结协议一致
- 评价样本：purge 后且标签非缺失；H=21 Validation 绝对/相对评价样本此前核对为 138911
- 概率映射只允许 Train 拟合；K=3；p_c=(n_c+1)/(n+3)
- 当前冻结预测器仅为 B0/B1/B2/B3；未冻结额外机器学习模型
- B0：Train 类别频率，D1/D2 分别估计
- B1：个股 Trend_21 符号；组内<200 回退 B0
- B2：市场 Trend_21 符号条件概率；组内<200 回退 B0
- B3：当日个股 Trend_21 截面五分位；当日有效股票<50 回退 B0
- 主评价股票-日等权；按日等权只作稳健性
- 主指标：自然对数 Log Loss、多分类 Brier、10 等宽箱最大类 ECE；D1/D2 均要求 ECE<=0.10
- G1/G2：点估计改善，且 LogLoss 与 Brier 配对差值 95% CI 上界均 < 0
- G2 要求同时优于 B1、B2、B3
- G3 使用固定 Train-B0
- Bootstrap：circular block，L(H)=H，确认性 L=21，B=1000，seed=21
- 1D 以交易日为抽样单位，抽中某日后保留该日全部有效股票
- D1、D2 独立生成器、独立判定
- OOS 仅在 Validation 满足冻结继续条件后一次性执行
- 不改标签、特征、基线、门槛
- 1D 预测能力不等于可交易 Alpha

约束事实：不改 Forward；不开 Paper/Live；勿重跑已完成审计；不重跑 1A。
