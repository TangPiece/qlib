# Stock_Direction_Phase1D_Pairwise_Completeness_Audit_v1

- 总 Gate：**PASS**
- 只读取既有 1D 产物；未重拟合、未重算预测指标、未重跑 Bootstrap、未跑 OOS
- 原始 D1/D2 结论保持：CONDITIONAL / CONDITIONAL
- 线级 G2 仍为 FAIL，解释 `NO_DEMONSTRATED_INCREMENTAL_VALUE`
- 反向配对 CI 由已存 delta_ci 反号得到；replicate 文件只保存抽样记录，不含逐次指标

## D2 RELATIVE_FLAT

- Train RELATIVE_FLAT=0；Validation RELATIVE_FLAT=0
- H=21 B0 三类概率：[0.42766079694721587, 0.5723355894352277, 3.613617556399536e-06]
- 其中 RELATIVE_FLAT 概率=3.6136175564e-06，仅为 Laplace 平滑先验 `(0+1)/(n+3)`
- 该先验不代表训练或验证数据证明了 FLAT 类别的预测能力

## D1 H=21 Validation 配对

| 配对 | 族 | LogLoss 差值 | LogLoss 95% CI | Brier 差值 | Brier 95% CI | 点估计方向 | 冻结判定 | 判定来源 |
|---|---|---:|---|---:|---|---|---|---|
| b1-b0 | G1 | -0.000484 | [-0.001979, 0.001111] | -0.000457 | [-0.001949, 0.001134] | BOTH_BETTER | CONDITIONAL | original_frozen_record |
| b2-b0 | G1 | 0.004943 | [-0.003316, 0.013300] | 0.004909 | [-0.003289, 0.013233] | BOTH_WORSE | FAIL | original_frozen_record |
| b3-b0 | G1 | 0.000523 | [0.000051, 0.001014] | 0.000609 | [0.000148, 0.001080] | BOTH_WORSE | FAIL | original_frozen_record |
| b1-b2 | G2_PAIR | -0.005427 | [-0.012637, 0.001731] | -0.005366 | [-0.012534, 0.001736] | BOTH_BETTER | CONDITIONAL | derived_from_existing_artifacts_same_frozen_rule |
| b1-b3 | G2_PAIR | -0.001007 | [-0.002788, 0.000799] | -0.001066 | [-0.002829, 0.000744] | BOTH_BETTER | CONDITIONAL | derived_from_existing_artifacts_same_frozen_rule |
| b2-b3 | G2_PAIR | 0.004420 | [-0.003794, 0.012878] | 0.004301 | [-0.003871, 0.012747] | BOTH_WORSE | FAIL | derived_from_existing_artifacts_same_frozen_rule |
| b2-b1 | G2_PAIR | 0.005427 | [-0.001731, 0.012637] | 0.005366 | [-0.001736, 0.012534] | BOTH_WORSE | FAIL | original_frozen_record |
| b3-b1 | G2_PAIR | 0.001007 | [-0.000799, 0.002788] | 0.001066 | [-0.000744, 0.002829] | BOTH_WORSE | FAIL | original_frozen_record |
| b3-b2 | G2_PAIR | -0.004420 | [-0.012878, 0.003794] | -0.004301 | [-0.012747, 0.003871] | BOTH_BETTER | CONDITIONAL | original_frozen_record |

## D2 H=21 Validation 配对

| 配对 | 族 | LogLoss 差值 | LogLoss 95% CI | Brier 差值 | Brier 95% CI | 点估计方向 | 冻结判定 | 判定来源 |
|---|---|---:|---|---:|---|---|---|---|
| b1-b0 | G1 | -0.000014 | [-0.000124, 0.000097] | -0.000017 | [-0.000125, 0.000091] | BOTH_BETTER | CONDITIONAL | original_frozen_record |
| b2-b0 | G1 | -0.001600 | [-0.003723, 0.000152] | -0.001590 | [-0.003675, 0.000123] | BOTH_BETTER | CONDITIONAL | original_frozen_record |
| b3-b0 | G1 | 0.000992 | [0.000035, 0.001943] | 0.000946 | [0.000008, 0.001876] | BOTH_WORSE | FAIL | original_frozen_record |
| b1-b2 | G2_PAIR | 0.001586 | [-0.000247, 0.003668] | 0.001572 | [-0.000226, 0.003627] | BOTH_WORSE | FAIL | derived_from_existing_artifacts_same_frozen_rule |
| b1-b3 | G2_PAIR | -0.001006 | [-0.002038, -0.000048] | -0.000964 | [-0.001973, -0.000027] | BOTH_BETTER | PASS | derived_from_existing_artifacts_same_frozen_rule |
| b2-b3 | G2_PAIR | -0.002592 | [-0.004877, -0.000552] | -0.002536 | [-0.004777, -0.000536] | BOTH_BETTER | PASS | derived_from_existing_artifacts_same_frozen_rule |
| b2-b1 | G2_PAIR | -0.001586 | [-0.003668, 0.000247] | -0.001572 | [-0.003627, 0.000226] | BOTH_BETTER | CONDITIONAL | original_frozen_record |
| b3-b1 | G2_PAIR | 0.001006 | [0.000048, 0.002038] | 0.000964 | [0.000027, 0.001973] | BOTH_WORSE | FAIL | original_frozen_record |
| b3-b2 | G2_PAIR | 0.002592 | [0.000552, 0.004877] | 0.002536 | [0.000536, 0.004777] | BOTH_WORSE | FAIL | original_frozen_record |

