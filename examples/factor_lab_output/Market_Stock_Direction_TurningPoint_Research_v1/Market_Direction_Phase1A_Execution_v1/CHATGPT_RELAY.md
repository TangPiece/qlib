【Cursor 执行完成回传】Market_Direction_Phase1A_Execution_v1

授权：AUTHORIZED_PHASE1A_ONLY
总 Gate：CONDITIONAL
G0=PASS；G1=CONDITIONAL；G2=FAIL；G3=PASS；G4=PASS
phase1d_execution_authorized = false
additional_ml_training_authorized = false
Paper=NO；Live=NO；Forward 未改；父标签未改。
仅拟合冻结 B0/B1/B2。未训练额外模型。未执行 1D/1B/1C。

必须区分：
- 预测能力是否成立：否。G1=CONDITIONAL
- 相对 B1/B2 增量是否成立：否。G2=FAIL，原因 NO_AUTHORIZED_CHALLENGER_BEYOND_B1_B2
- 时间稳定性是否成立：线级 G3=PASS，但 G3_B1=PASS、G3_B2=FAIL
- 进一步研究/交易资格：不具备

样本 H=21：Train 953；Validation 464；OOS 标注日 938（只计数）
G0：标签行 2418；对齐失败 0；purge 泄漏 0；Trend_21/MA 研究日缺失 0

H=21 Validation：
- B0 LogLoss 0.765045；Brier 0.569721；ECE 0.226591
- B1 LogLoss 0.773162；Brier 0.576075；ECE 0.234041；G1_B1=FAIL
- B2 LogLoss 0.754691；Brier 0.541312；ECE 0.124561；G1_B2=CONDITIONAL
- B1-B0 LogLoss 差值 CI [-0.00344, 0.02042]；Brier 差值 CI [-0.00457, 0.01801]
- B2-B0 LogLoss 差值 CI [-0.12680, 0.09925]；Brier 差值 CI [-0.13231, 0.07393]
- 三条基线 ECE 均 > 0.10

G3 H=21：
- B1 2021 LL 0.744455 < B0 0.750478；2022 LL 0.804727 vs B0 0.781063，未超 1.05 倍
- B2 2021 LL 0.844925 > 1.05*B0 0.750478；2022 LL 0.655475 < B0 0.781063

Bootstrap：circular block；L(H)=H；确认性 L=21；B=1000；seed=21；numpy 2.0.2 PCG64；已保存每次区块起点、抽样日期、有效样本数、配对标识。

OOS：未执行预测评价。依据：Validation 未同时满足 G0/G1/G2/G3 全部 PASS。

偏离：本次授权仅 B0/B1/B2，无 G2 挑战者。市场标签无 FLAT；平滑 FLAT 仅为先验。ROC-AUC 缺类不可验证。

约束事实：勿重跑已完成审计；不改 Forward；不开 Paper/Live；OOS 未用于改判。
