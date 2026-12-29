# Market_Direction_Phase1A_Execution_v1

- 总 Gate：**CONDITIONAL**
- 授权：`AUTHORIZED_PHASE1A_ONLY`
- G0=PASS；G1=CONDITIONAL；G2=FAIL；G3=PASS；G4=PASS
- Paper=NO；Live=NO；Forward 未改；父标签未改
- 仅拟合 B0/B1/B2；未训练额外模型；未执行 1D/1B/1C
- OOS 预测评价：未执行
- OOS 依据：Validation 未同时满足 G0/G1/G2/G3 全部 PASS

## 必须区分的四件事

| 问题 | 结论 |
|---|---|
| 预测能力是否成立 | 未成立。G1=CONDITIONAL。B1 相对 B0 失败；B2 点估计优于 B0，但 ECE=0.125>0.10 且 CI 不支持 |
| 相对简单基线是否有增量 | 不成立。G2=FAIL，原因 `NO_AUTHORIZED_CHALLENGER_BEYOND_B1_B2` |
| 时间稳定性是否成立 | 线级 G3=PASS，但是由 B1 的年度规则通过；B2 的 G3=FAIL |
| 是否具备进一步研究资格 | 不具备把 1A 升级为交易/组合研究的条件。1D 仍须独立授权，且不依赖本结果 |

任一单项成立不代表具备实战资格。总 Gate 不是 PASS。

## 样本

H=21：Train 953；Validation 464；OOS 标注日 938（仅计数，未评价）。  
全部 H 的 Train/Validation/OOS 样本数见 G0 审计。对齐失败 0；Purging 泄漏 0。

## H=21 Validation 主结果

| 基线 | Log Loss | Brier | ECE |
|---|---|---|---|
| B0 | 0.765045 | 0.569721 | 0.226591 |
| B1 | 0.773162 | 0.576075 | 0.234041 |
| B2 | 0.754691 | 0.541312 | 0.124561 |

配对差值 95% CI：

- B1−B0 Log Loss：[-0.00344, 0.02042]；Brier：[-0.00457, 0.01801]
- B2−B0 Log Loss：[-0.12680, 0.09925]；Brier：[-0.13231, 0.07393]

B2 的 ECE 未达到 `<=0.10`。三条基线在 Validation H=21 上 ECE 均高于 0.10。

## G3 年度

B1：2021 Log Loss 低于 Train-B0；2022 不低于，但未超过 1.05 倍。G3_B1=PASS。  
B2：2021 Log Loss 高于 Train-B0 的 1.05 倍。G3_B2=FAIL。

## 其他期限（只描述，不改主结论）

Validation Log Loss：H=5/10/21/42/63 上 B2 低于 B0；H=1 上 B2 高于 B0。这些结果不进入主 Gate。

## 偏离与限制

- 本次无 B1/B2 之外的授权挑战者，G2 按预注册记 FAIL
- 市场标签无 FLAT；平滑 FLAT 概率只是加一先验
- ROC-AUC 在仅两类出现时不可验证
- Bootstrap：circular，L=H，B=1000，seed=21，numpy 2.0.2，PCG64；复现记录已保存
