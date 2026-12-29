# V2_P1_Final_Archive

> ChatGPT 最终收尾裁决落地：P1 **正式归档**。本文件为归档声明（事实+冻结），不含下一步菜单。

## 归档状态

| 项 | 值 |
|---|---|
| package | Quant_Model_Research_v2 |
| phase | P1_Final_Archive |
| P1_Quality_Audit_Closure | PASS |
| p1_prediction_quality_verdict | CONDITIONAL |
| p1_training_verdict | PASS |
| archive_status | ARCHIVED |
| Paper | NO |
| Live | NO |
| Forward | 未改 |

## 质量裁决（保持）

- IC/ICIR 重算 PASS；V2_2026 成熟度截断 PASS
- 预测质量 = **CONDITIONAL**（有条件通过），不因归档升格为无条件 PASS
- 不反复审计；不改模型；不开新训练；不进 P2/P3；不做交易回测

## 模型角色（冻结）

| 模型 | 角色 |
|---|---|
| Ridge | **唯一优先前瞻验证候选** |
| LightGBM | 历史结果保留；不进入 2027 前瞻主线 |
| DoubleEnsemble | 历史结果保留；增量价值未证明；不进入 2027 前瞻主线 |

三模型 P1 全部窗的 pred / 指标 / 报告 **全部保留**，不得覆盖。

## P1A DoubleEnsemble 溯源永久标记

| 项 | 值 |
|---|---|
| permanent_tag | `PREDICTION_PRESERVED_MODEL_PROVENANCE_INCOMPLETE` |
| meaning | 冻结 pred/指标为 SSOT；修复后 de_model.pkl 非 bit 同源 |
| pred_DoubleEnsemble sha256 | `f6817969339e6522e4766bc54609b9a736422bccdf2540300f43bb6a18e9d15e` |
| repaired de_model sha256 | `4fdd30e9a3850993ba9c03ca3ac62c062a3dcc5d75820725372fee94d5f73076` |
| corr(repredict, frozen_pred) | ≈0.982 |

禁止：用修复模型重生成预测替换；为一致而重训。

## 已冻结 Ridge 产物指纹（引用，不重训）

| window | ridge_model sha256 | pred_Ridge sha256 |
|---|---|---|
| P1A | `10a06eafaa24ae03a1bf38d826fcafe0a8a5c63cf6c2729b3fa9aba974606aa8` | `0bb98c6d38c490b43d423c4a34fd7911e09fdaea97232a47db738af3c5bfc2d9` |
| V2_2023 | `129e2e9c130309e3bb006aa20852eec020abfa38fc6d893c1b4bbf2c38d1b3a3` | `a2952ad7a8a0208d63e5067d262d73857bd77e2bc394df55b8f4b17820ce282b` |
| V2_2024 | `b5f6ddfb2b422273c6abd712571ec0a9fe5049e7d418915f138861225ed44efb` | `df7b483c45f4571f903424f586a5fa40fba72e83a3c52d090c832ed3e165d3b7` |
| V2_2025 | `6b67d999f2f91dbdbb5d1e17ebdf4cd70640155fa1bc49fbfe260f345cfe00b4` | `b206826c5a2e94428fe461444b1be0b198c7a4e8526cec60b5bbc6f10fe1a5fb` |
| V2_2026 | `9e9a8a83f6845276940629e682a6c37a299be2ee220d892632713927290bb15c` | `be4dfc9df1eb9d58fe4cec0c970b84d1e4ec3986c0519abe7c2da38174dfb69d` |

## 禁止项（归档后仍生效）

- 禁止反复质量审计 / 改模型 / 新训练 / 搜参
- 禁止进 P2/P3
- 禁止交易回测；COST_V1_CA = BLOCKED
- 禁止 Paper / Live
- 禁止修改 EP Forward journal / meta
- 禁止为归档“好看”覆盖历史产物
- 预测质量 ≠ 交易资格

## 相关已落盘文件名（无路径）

- `V2_P1_Quality_Audit_Closure_Pack.md`
- `Quant_Model_2027_Prospective_Validation_Protocol_v1.md`
- `Quant_Model_2027_Prospective_Validation_Protocol_v1.json`
- `CHATGPT_RELAY.md`
- `gate.json`

